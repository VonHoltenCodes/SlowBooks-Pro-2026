# ============================================================================
# IIF Import Service — Parse Intuit Interchange Format files into SlowBooks
#
# Handles IIF files exported from QuickBooks 2003 Pro (and compatible versions).
# The parser is forgiving: it skips unknown sections, tolerates missing fields,
# and collects per-row errors instead of aborting the entire import.
#
# Import order mirrors dependency chain:
#   classes -> accounts -> customers -> vendors -> items -> transactions
#
# Duplicate detection: matches on name (accounts, customers, vendors, items)
# or document number (invoices, payments) to prevent re-import collisions.
# ============================================================================

import logging
import re
from datetime import datetime, date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.accounts import Account, AccountType, DetailType, detail_label
from app.models.classes import TxnClass
from app.models.contacts import Customer, Vendor
from app.models.items import Item, ItemType
from app.models.invoices import Invoice, InvoiceLine, InvoiceStatus
from app.models.payments import Payment, PaymentAllocation
from app.models.estimates import Estimate, EstimateLine, EstimateStatus
from app.models.bills import Bill, BillLine, BillStatus
from app.models.transactions import Transaction
from app.services.account_label import label_for
from app.services.column_fit import add_notes, fit_notes, fit_to_columns
from app.services.csv_export import strip_formula_guard
from app.services.iif_common import (
    IIF_SKIPPED_TYPES,
    IIF_TO_ACCOUNT_TYPE,
    IIF_TO_DETAIL_TYPE,
    IIF_TO_ITEM_TYPE,
)
from app.services.jobs_service import (
    find_customer,
    find_job,
    find_sub_customer,
    nested_customer_job,
    resolve_customer_and_job,
    split_customer_job,
)
from app.services.name_case import normalize_name
from app.services.accounting import (
    _q,
    create_journal_entry,
    get_ar_account_id,
    get_default_income_account_id,
)
from app.services.safe_errors import DataProblem, safe_message

logger = logging.getLogger(__name__)

# ============================================================================
# IIF Parser
# ============================================================================


def parse_iif(content: str) -> dict:
    """Parse IIF file content into structured sections.

    Returns dict with keys like "ACCNT", "CLASS", "CUST", "VEND",
    "INVITEM", and "TRNS" (list of transaction blocks).

    Each list/row section contains dicts keyed by header field names.
    Transaction blocks group TRNS + SPL lines until ENDTRNS.
    """
    result = {
        "ACCNT": [],
        # QuickBooks exports the class list separately from transactions
        # (File > Utilities > Export > Lists > Class List). A transaction
        # IIF only ever carries CLASS as a column on SPL rows, never the
        # definitions — so without this section there is nothing for
        # _block_classes to find; a class a block names that the list did not
        # carry is created on first sight (#308).
        "CLASS": [],
        "CUST": [],
        "VEND": [],
        "INVITEM": [],
        "TRNS": [],  # list of transaction blocks: [{"trns": dict, "spl": [dict]}]
    }

    # Normalize line endings
    content = content.replace("\r\n", "\n").replace("\r", "\n")
    lines = content.split("\n")

    headers = {}  # section_type -> [field_names]
    current_txn = None  # accumulator for TRNS/SPL/ENDTRNS blocks

    for line in lines:
        line = line.rstrip()
        if not line:
            continue

        fields = line.split("\t")
        row_type = fields[0].strip()

        # Header row — defines columns for subsequent data rows
        if row_type.startswith("!"):
            section = row_type[1:]  # strip the !
            headers[section] = [f.strip() for f in fields]
            continue

        # ENDTRNS — close current transaction block
        if row_type == "ENDTRNS":
            if current_txn:
                result["TRNS"].append(current_txn)
                current_txn = None
            continue

        # TRNS line — start new transaction block
        if row_type == "TRNS":
            if current_txn:
                # Previous block wasn't closed — save it anyway
                result["TRNS"].append(current_txn)
            hdr = headers.get("TRNS", [])
            row_dict = _fields_to_dict(hdr, fields)
            current_txn = {"trns": row_dict, "spl": []}
            continue

        # SPL line — add split to current transaction
        if row_type == "SPL":
            hdr = headers.get("SPL", [])
            row_dict = _fields_to_dict(hdr, fields)
            if current_txn:
                current_txn["spl"].append(row_dict)
            continue

        # List rows: ACCNT, CLASS, CUST, VEND, INVITEM
        if row_type in result and row_type != "TRNS":
            hdr = headers.get(row_type, [])
            row_dict = _fields_to_dict(hdr, fields)
            result[row_type].append(row_dict)

    # Handle unclosed transaction block
    if current_txn:
        result["TRNS"].append(current_txn)

    return result


def _unquote_iif(raw: str) -> str:
    """Drop the double quotes IIF wraps around any field containing a comma.

    QuickBooks quotes such fields on export (``"ACME, Inc."``); the quotes are
    delimiters, not part of the value, so they must not reach the database.
    Only a matched surrounding pair is removed, so a name that legitimately
    ends in a quote character survives. Inside the pair a quote mark is
    written twice (``"The ""Best"" Co"``), and comes back as one.
    """
    value = raw.strip()
    if len(value) >= 2 and value.startswith('"') and value.endswith('"'):
        return value[1:-1].replace('""', '"').strip()
    return value


# Where a file names a customer, vendor or account: the list rows' own NAME,
# and every place a transaction or an item points at one. Items keep the
# names they were typed with (they are often part numbers), so an item's
# own NAME and a line's INVITEM are not here.
_RETITLED_FIELDS = {
    "ACCNT": ("NAME",),
    "CUST": ("NAME",),
    "VEND": ("NAME",),
    "INVITEM": ("ACCNT",),
}
_RETITLED_TXN_FIELDS = ("NAME", "ACCNT")


def retitle_all_caps(parsed: dict) -> list[tuple[str, str]]:
    """Rewrite the ALL-CAPS names in a parsed file as normal capitalization.

    Asked for with the import's "Change ALL-CAPS names" box (#195,
    @TheLocalW). Every place a name appears is rewritten the same way, so a
    bill for "ACME TOOLING, INC." still finds the vendor row that became
    "ACME Tooling, Inc.". Returns each distinct change once: the accounts',
    customers' and vendors' own rows first, then what the transactions add.
    """
    changes: dict[str, str] = {}

    def fix(row: dict, field: str) -> None:
        value = row.get(field)
        if not value:
            return
        new = normalize_name(value)
        if new and new != value:
            row[field] = new
            changes.setdefault(value, new)

    for section, fields in _RETITLED_FIELDS.items():
        for row in parsed.get(section, []):
            for field in fields:
                fix(row, field)
    for block in parsed.get("TRNS", []):
        for row in [block["trns"], *block["spl"]]:
            for field in _RETITLED_TXN_FIELDS:
                fix(row, field)
    return list(changes.items())


def _fields_to_dict(header: list, fields: list) -> dict:
    """Map positional fields to named dict using header row."""
    d = {}
    for i, name in enumerate(header):
        if name.startswith("!"):
            name = name[1:]  # strip ! from first field if present
        if i < len(fields):
            d[name] = strip_formula_guard(_unquote_iif(fields[i]))
        else:
            d[name] = ""
    return d


def _named(db: Session, model, name: str):
    """The row called ``name``: exact first, then in any case.

    QuickBooks keeps one name per customer, vendor or account whatever its
    case, and an import with "Change ALL-CAPS names" stores BOB JONES as Bob
    Jones. A later file, or an earlier import, that spells the name the other
    way means the same record; matching exactly made a second one, and a bill
    for "ACME TOOLING, INC." could not find the vendor imported as "ACME
    Tooling, Inc." (#195). ``lower()`` equality, not ``ilike``: a ``%`` or
    ``_`` in a name is a character, not a wildcard.
    """
    if not name:
        return None
    q = db.query(model)
    if model is Customer:
        # A bare name is a top-level customer (#638): a sub-customer is
        # reached only as "Parent:Sub", through find_sub_customer, so a
        # file's "Smith" is not the tenant "Oak St:Smith".
        q = q.filter(Customer.parent_customer_id.is_(None))
    row = q.filter(model.name == name).first()
    if row is None:
        row = (
            q.filter(func.lower(model.name) == name.lower()).order_by(model.id).first()
        )
    return row


def _nested_name_warning(name: str, sub_customers: bool) -> str:
    """How a "A:B:C" name is flattened (#638 review): one level deep, said
    in the import result rather than silently."""
    parent_name, child = split_customer_job(name)
    what = "sub-customer" if sub_customers else "job"
    return (
        f"Customer '{name}' has more than one level; imported as "
        f"'{parent_name}' with {what} '{child}' (one level deep)"
    )


def _warn_nested_name(warnings, name: str, sub_customers: bool) -> None:
    if warnings is None or not nested_customer_job(name):
        return
    message = _nested_name_warning(name, sub_customers)
    if message not in warnings:
        warnings.append(message)


def _parse_iif_date(s: str) -> date:
    """Parse MM/DD/YYYY date string from IIF."""
    if not s:
        return None
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _parse_decimal(s: str) -> Decimal:
    """Parse a decimal string, returning 0 on failure.

    Handles QB Mac / international formats that wrap amounts in double quotes
    with thousands separators, e.g. `"99,250.02"` or `"-1,725.00"`.
    """
    if not s:
        return Decimal("0")
    try:
        cleaned = s.strip().strip('"').replace(",", "")
        if not cleaned:
            return Decimal("0")
        return Decimal(cleaned)
    except InvalidOperation:
        return Decimal("0")


# Well-known IIF account names mapped to standard SlowBooks account numbers.
# Used as fallback when name-based lookup fails during import.
_WELL_KNOWN_ACCOUNTS = {
    "accounts receivable": "1100",
    "a/r": "1100",
    "trade receivables": "1100",
    "undeposited funds": "1200",
    "inventory asset": "1300",  # QuickBooks' name for the inventory account
    "accounts payable": "2000",
    "a/p": "2000",
    "trade payables": "2000",
    "sales tax payable": "2200",
    "checking": "1000",
    "savings": "1010",
    "service income": "4000",
    "product sales": "4100",
    "material income": "4200",
    "labor income": "4300",
    "other income": "4900",
    "cost of goods sold": "5000",
    "cogs": "5000",
}


def _find_account(db: Session, name: str) -> Account:
    """Find an account by name with fallback strategies.

    1. Exact name match
    2. Case-insensitive name match
    3. Well-known account name → account number mapping
    """
    if not name:
        return None

    # 1. Exact match
    acct = db.query(Account).filter(Account.name == name).first()
    if acct:
        return acct

    # 2. Case-insensitive match
    acct = db.query(Account).filter(Account.name.ilike(name)).first()
    if acct:
        return acct

    # 3. Well-known name → account number fallback
    acct_num = _WELL_KNOWN_ACCOUNTS.get(name.lower().strip())
    if acct_num:
        acct = db.query(Account).filter(Account.account_number == acct_num).first()
        if acct:
            return acct

    # 4. "Parent:Child". The list import keeps a sub-account under its own
    # name with its parent linked, and a transaction names the whole path, so
    # a bill to "Automobile Expense:Gasoline" was refused as not found. The
    # sub-account whose parents match the path, in any case; else the only
    # account with that name if it has no parent (the file's list may not
    # have carried one). One under a different parent is not it: posting an
    # Automobile:Gas bill to Utilities:Gas would be wrong in silence.
    if ":" in name:
        parts = [part.strip() for part in name.split(":") if part.strip()]
        leaf, parents = parts[-1], parts[:-1]
        candidates = (
            db.query(Account)
            .filter(func.lower(Account.name) == leaf.lower())
            .order_by(Account.id)
            .all()
        )
        for acct in candidates:
            if _under(acct, parents):
                return acct
        if len(candidates) == 1 and candidates[0].parent_id is None:
            return candidates[0]

    return None


def _account_at_path(db: Session, segments: list, acct_type=None):
    """The account whose name is the last of ``segments`` (in any case) and
    which sits under exactly the parents before it (none for a top-level
    name); of the type given, when several share the path."""
    if not segments:
        return None
    leaf, parents = segments[-1], segments[:-1]
    candidates = (
        db.query(Account)
        .filter(func.lower(Account.name) == leaf.lower())
        .order_by(Account.id)
        .all()
    )
    found = [
        acct
        for acct in candidates
        if (_under(acct, parents) if parents else acct.parent_id is None)
    ]
    if acct_type is not None:
        typed = [acct for acct in found if acct.account_type == acct_type]
        if typed:
            return typed[0]
        return None if found else None
    return found[0] if found else None


def _under(acct: Account, parents: list) -> bool:
    """Whether ``acct`` sits under exactly this chain of parent names."""
    node = acct.parent
    for want in reversed(parents):
        if node is None or node.name.lower() != want.lower():
            return False
        node = node.parent
    return True


# ============================================================================
# Import Functions
# ============================================================================


# Read off the column rather than hardcoding 100, so the two can't drift.
_CLASS_NAME_MAX = TxnClass.__table__.c.name.type.length


def import_classes(db: Session, rows: list) -> dict:
    """Import class-list rows (!CLASS) from IIF.

    Names are stored verbatim, including QuickBooks' "Parent:Child"
    subclass path. Classes are flat here, but the SPL CLASS column uses
    that same full path, so keeping it intact is exactly what makes the
    two match at transaction time.
    """
    imported = 0
    errors = []

    for i, row in enumerate(rows):
        sp = db.begin_nested()
        try:
            name = row.get("NAME", "").strip()
            if not name:
                errors.append({"row": i + 1, "message": "Missing class NAME"})
                sp.rollback()
                continue

            # Deliberately NOT truncated the way vendor/customer names are.
            # A shortened class still imports but then matches no SPL CLASS
            # value, so the problem resurfaces as a puzzling "class not
            # found" on every transaction that cites it. Refuse the one row
            # and name the limit instead.
            if len(name) > _CLASS_NAME_MAX:
                errors.append(
                    {
                        "row": i + 1,
                        "message": (
                            f"Class '{name[:40]}...' is {len(name)} characters, "
                            f"over the {_CLASS_NAME_MAX}-character limit — "
                            f"shorten it in QuickBooks and re-export"
                        ),
                    }
                )
                sp.rollback()
                continue

            # Case-insensitive dedup, matching both resolve_class_id's lookup
            # and POST /api/classes' conflict check, so re-importing the same
            # list is a no-op rather than a unique-constraint failure.
            existing = db.query(TxnClass).filter(TxnClass.name.ilike(name)).first()
            if existing:
                sp.rollback()
                continue

            # QuickBooks flags inactive list entries with HIDDEN=Y, which is
            # what archived means here: kept on historical rows, absent from
            # entry-form dropdowns. Missing column -> "" -> active.
            hidden = row.get("HIDDEN", "").strip().upper() in ("Y", "YES", "TRUE")

            db.add(TxnClass(name=name, is_archived=hidden))
            db.flush()
            sp.commit()
            imported += 1

        except Exception as e:
            sp.rollback()
            errors.append({"row": i + 1, "message": safe_message(e, "IIF import")})

    return {"imported": imported, "errors": errors}


def import_accounts(db: Session, rows: list) -> dict:
    """Import account rows from IIF into SlowBooks.

    Handles colon-separated parent:child names by creating parents first.
    Skips accounts that already exist (matched by name or account_number).

    Collects per-account OBAMOUNT values so the caller can build a single
    opening-balance journal entry. Mac QuickBooks exports often carry all
    opening balances in the ACCNT rows themselves and omit the TRNS section
    entirely, so without this the imported books have zero balances.
    """
    imported = 0
    errors = []
    warnings = []
    # {account_id: Decimal} — summed per account, fed to _create_opening_balance_entry.
    # Multiple IIF rows can collapse onto the same DB account when dedup matches
    # by account_number (e.g. IIF "Opening Bal Equity" #3200 + our seeded
    # "Retained Earnings" #3200); we sum their OBAMOUNTs and warn.
    ob_map: dict = {}
    # {account_id: source_name} — track which IIF row first set an OBAMOUNT so
    # we can warn on collisions.
    ob_first_source: dict = {}

    # Sort so parents come before children (fewer colons first)
    rows.sort(key=lambda r: r.get("NAME", "").count(":"))

    # Opening balances an earlier import of the lists already posted: an
    # account's balance is posted once. A second upload of the same lists
    # posted every balance again (2.23.4 gate, NEW-127).
    from app.models.transactions import Transaction, TransactionLine

    already_opened = {
        aid
        for (aid,) in db.query(TransactionLine.account_id)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .filter(
            Transaction.source_type == "iif_import",
            Transaction.reference == "IIF-OPENING",
        )
    }
    # Opening balances come with a company's FIRST import of the lists. A
    # later import posts none: lists imported on an older version, whose
    # matching merged accounts wrongly, and imported again here would make
    # the right accounts beside the wrong ones and post their balances a
    # second time, the same debt twice (2.23.4 gate, NEW-128). Accounts
    # created now that carry a balance in the file are named instead, for
    # the person to enter any that are real.
    opened_before = bool(already_opened)
    not_again = 0
    unposted: list[str] = []
    merged: list[str] = []
    skipped_nonposting: list[str] = []
    kept_detail: list[str] = []

    for i, row in enumerate(rows):
        sp = db.begin_nested()  # savepoint — isolate per-row failures
        try:
            full_name = row.get("NAME", "").strip()
            if not full_name:
                errors.append({"row": i + 1, "message": "Missing account NAME"})
                sp.rollback()
                continue

            iif_type = row.get("ACCNTTYPE", "").strip().upper()
            if iif_type in IIF_SKIPPED_TYPES:
                # Estimates and purchase orders: no ledger account here, and
                # one made an asset would go back out as a posting account
                skipped_nonposting.append(full_name)
                sp.rollback()
                continue
            # The detail type is QuickBooks' type; the base type follows
            # from it (#390). Unknown types stay Expense, as before.
            detail = IIF_TO_DETAIL_TYPE.get(iif_type, DetailType.EXPENSE)
            acct_type = IIF_TO_ACCOUNT_TYPE.get(iif_type, AccountType.EXPENSE)
            acct_num = row.get("ACCNUM", "").strip() or None

            # An account is its whole path. "Job Expenses:Job Materials:
            # Fountains & Garden Lighting" (an expense) and "Landscaping
            # Services:Job Materials:Fountains & Garden Lighting" (income)
            # share a leaf and a parent's name and are two accounts; the
            # import matched by the leaf alone, or by the number alone, and
            # merged them in silence (2.23.4 gate, W-5). The match is the
            # same leaf under the same parents, of the same type; a
            # top-level QuickBooks name the chart knows by another name
            # (_WELL_KNOWN_ACCOUNTS) is that account; a number is never a
            # match by itself.
            segments = [part.strip() for part in full_name.split(":") if part.strip()]
            name = segments[-1]
            parent = _account_at_path(db, segments[:-1]) if len(segments) > 1 else None
            parent_id = parent.id if parent is not None else None
            existing = _account_at_path(db, segments, acct_type)
            if existing is None and len(segments) == 1:
                known = _WELL_KNOWN_ACCOUNTS.get(name.lower())
                if known:
                    candidate = (
                        db.query(Account)
                        .filter(Account.account_number == known)
                        .first()
                    )
                    if candidate is not None and candidate.account_type == acct_type:
                        existing = candidate
                        if candidate.name.lower() != name.lower():
                            merged.append(
                                f"'{full_name}' is the chart's "
                                f"{label_for(candidate, db)}"
                            )
            if existing is None:
                other = _account_at_path(db, segments)
                if other is not None:
                    warnings.append(
                        f"'{full_name}' is a{'n' if acct_type.value[0] in 'aeiou' else ''} "
                        f"{acct_type.value} account in the file, and the chart's "
                        f"'{other.name}' is a{'n' if other.account_type.value[0] in 'aeiou' else ''} "
                        f"{other.account_type.value} account: the file's was created "
                        f"beside it, not merged into it"
                    )

            # Parse OBAMOUNT (QB convention: positive = debit-side).
            obamount = _parse_decimal(row.get("OBAMOUNT", ""))

            if existing:
                sp.rollback()
                # The chart's detail type is the user's: an import never
                # changes it, and says where the file's differs
                if iif_type in IIF_TO_DETAIL_TYPE and existing.detail_type != (
                    detail.value
                ):
                    kept_detail.append(
                        f"'{full_name}' is {detail_label(detail)} in the file and "
                        f"{detail_label(existing.detail_type)} in the chart"
                    )
                if obamount != 0:
                    if opened_before:
                        not_again += 1
                    elif existing.id in ob_map:
                        warnings.append(
                            f"IIF account '{full_name}' deduplicated onto existing "
                            f"'{existing.name}' which already received an opening "
                            f"balance from '{ob_first_source[existing.id]}'. Summing "
                            f"both OBAMOUNTs into '{existing.name}'."
                        )
                        ob_map[existing.id] += obamount
                    else:
                        ob_map[existing.id] = obamount
                        ob_first_source[existing.id] = full_name
                continue

            if acct_num:
                clash = (
                    db.query(Account).filter(Account.account_number == acct_num).first()
                )
                if clash is not None:
                    warnings.append(
                        f"'{full_name}' keeps its name; its number {acct_num} is the "
                        f"chart's {label_for(clash, db)}, so it comes in "
                        f"without a number"
                    )
                    acct_num = None

            acct = Account(
                name=name,
                account_type=acct_type,
                account_number=acct_num,
                description=row.get("DESC", "").strip() or None,
                parent_id=parent_id,
                is_active=True,
                # QuickBooks' BANK and CCARD accounts are registers here too,
                # so Banking lists them (they came in as plain assets and
                # liabilities: 2.23.4 gate, W-4)
                bank_kind={"BANK": "bank", "CCARD": "credit_card"}.get(iif_type),
                detail_type=detail,
            )
            db.add(acct)
            db.flush()
            if acct.detail_type != detail.value:
                # AR / AP away from 1100 / 2000, or a sub-account that takes
                # its parent's: the model settled it (Account._settle_...)
                kept_detail.append(
                    f"'{full_name}' is {detail_label(detail)} in the file and came "
                    f"in as {detail_label(acct.detail_type)}"
                )
            if obamount != 0:
                if opened_before:
                    unposted.append(
                        f"'{full_name}' {abs(obamount):,.2f} "
                        f"{'debit' if obamount > 0 else 'credit'}"
                    )
                else:
                    ob_map[acct.id] = obamount
                    ob_first_source[acct.id] = full_name
            sp.commit()
            imported += 1

        except Exception as e:
            sp.rollback()
            errors.append({"row": i + 1, "message": safe_message(e, "IIF import")})

    # Both lists whole, however long: the person works from them (they
    # stopped at twelve, "and 15 more", and the rest appeared nowhere:
    # 2.23.4 gate, W-6)
    if merged:
        warnings.append("Matched to the chart by a name it knows: " + "; ".join(merged))
    if skipped_nonposting:
        warnings.append(
            "Non-posting accounts (QuickBooks keeps estimates and purchase orders "
            "in them) are not ledger accounts here and were skipped: "
            + "; ".join(skipped_nonposting)
        )
    if kept_detail:
        warnings.append(
            "Detail types differ (the chart's are kept; change one on the Chart of "
            "Accounts page): " + "; ".join(kept_detail)
        )
    if opened_before and (not_again or unposted):
        text = (
            "This company's opening balances came with an earlier import of the "
            "lists, so none were posted this time"
        )
        if not_again:
            text += f": {not_again} account(s) already here keep the balance they have"
        if unposted:
            text += (
                f"; {len(unposted)} account(s) created now carry a balance in the "
                "file, not posted: "
                + "; ".join(unposted)
                + ". Enter any that are real as an opening balance by hand"
            )
        warnings.append(text + ".")

    # Build a single opening-balance journal entry from OBAMOUNT values
    # (dropping any that summed to exactly zero after merging).
    opening_balances = [(aid, amt) for aid, amt in ob_map.items() if amt != 0]
    ob_result = _create_opening_balance_entry(db, opening_balances)
    if ob_result.get("warning"):
        warnings.append(ob_result["warning"])

    return {
        "imported": imported,
        "errors": errors,
        "warnings": warnings,
        "opening_balance": ob_result,
    }


def _create_opening_balance_entry(db: Session, balances: list) -> dict:
    """Create a single balanced journal entry for account opening balances.

    QB IIF convention: OBAMOUNT is the debit-side value.
      positive  -> DR the account
      negative  -> CR the account (abs value)
    Any residual imbalance (rounding, or accounts we couldn't resolve) is
    plugged to Retained Earnings (account 3200) so the entry always balances.
    """
    from datetime import date as _date
    from app.services.accounting import create_journal_entry

    if not balances:
        return {"created": False}

    lines = []
    total = Decimal("0")
    for acct_id, amount in balances:
        if amount > 0:
            lines.append(
                {
                    "account_id": acct_id,
                    "debit": amount,
                    "credit": Decimal("0"),
                    "description": "Opening balance (IIF import)",
                }
            )
        else:
            lines.append(
                {
                    "account_id": acct_id,
                    "debit": Decimal("0"),
                    "credit": -amount,
                    "description": "Opening balance (IIF import)",
                }
            )
        total += amount

    # Plug any residual to Retained Earnings so the JE balances
    if total != 0:
        plug = (
            db.query(Account).filter(Account.account_number == "3200").first()
            or db.query(Account)
            .filter(Account.name.ilike("Opening%Balance%Equity%"))
            .first()
            or db.query(Account)
            .filter(Account.name.ilike("Retained%Earnings%"))
            .first()
        )
        if not plug:
            return {
                "created": False,
                "warning": "Could not find Retained Earnings / Opening Balance Equity "
                "account to balance opening entry; opening balances skipped.",
            }
        if total > 0:
            lines.append(
                {
                    "account_id": plug.id,
                    "debit": Decimal("0"),
                    "credit": total,
                    "description": "Opening balance plug",
                }
            )
        else:
            lines.append(
                {
                    "account_id": plug.id,
                    "debit": -total,
                    "credit": Decimal("0"),
                    "description": "Opening balance plug",
                }
            )

    try:
        txn = create_journal_entry(
            db,
            _date.today(),
            "Opening balances (IIF import)",
            lines,
            source_type="iif_import",
            reference="IIF-OPENING",
        )
        return {
            "created": True,
            "transaction_id": txn.id,
            "line_count": len(lines),
        }
    except Exception as e:
        logger.exception("Failed to create opening balance journal entry")
        return {
            "created": False,
            "warning": "Opening balance journal entry failed: "
            + safe_message(e, "IIF opening balances"),
        }


def _customer_fields(row: dict) -> dict:
    """A CUST row's contact fields, as Customer takes them. QuickBooks
    keeps a customer's bill-to address in BADDR1-5 and the ship-to in
    SADDR1-5 (an older file may have ADDR1-5)."""
    a = _address(row, "BADDR")
    # the first ADDR line is who the bill goes to, as the import always read
    # it, unless it reads as part of the address. A file with both sets
    # takes ADDR1-5 whenever they hold an address, as the import always did
    old = _address(_owner_line(row)[1], name_first=False)
    if any(old[k] for k in ("street1", "street2", "city", "state", "zip")):
        a = {**old, "country": old["country"] or a["country"]}
    sh = _address(row, "SADDR")
    fields = dict(
        company=row.get("COMPANYNAME", "").strip() or None,
        email=row.get("EMAIL", "").strip() or None,
        phone=row.get("PHONE1", "").strip() or None,
        mobile=row.get("PHONE2", "").strip() or None,
        bill_address1=a["street1"],
        bill_address2=a["street2"],
        bill_city=a["city"],
        bill_state=a["state"],
        bill_zip=a["zip"],
        terms=row.get("TERMS", "").strip() or "Net 30",
        tax_id=row.get("TAXID", "").strip() or None,
        credit_limit=_parse_decimal(row.get("LIMIT", "")) or None,
        # a customer QuickBooks marks non-taxable stays so (#864); a row
        # that says nothing is taxable, as before
        is_taxable=row.get("TAXABLE", "").strip().upper() != "N",
        is_active=True,
    )
    if a["country"]:
        fields["bill_country"] = a["country"]
    if any(sh.values()):
        fields.update(
            ship_address1=sh["street1"],
            ship_address2=sh["street2"],
            ship_city=sh["city"],
            ship_state=sh["state"],
            ship_zip=sh["zip"],
        )
        if sh["country"]:
            fields["ship_country"] = sh["country"]
    return fields


def import_customers(db: Session, rows: list, sub_customers: bool = False) -> dict:
    """Import customer rows from IIF.

    ``sub_customers`` (#638): the file's "Customer:Job" rows are
    sub-customers (a tenant under a property), each with the contact
    details its row carries, not jobs. QuickBooks Desktop spells a job and
    a sub-customer the same way, so the person importing says which the
    file holds; off, a child row is a job, as it always was.
    """
    imported = 0
    errors = []
    warnings: list[str] = []

    for i, row in enumerate(rows):
        sp = db.begin_nested()
        try:
            name = row.get("NAME", "").strip()[:200]
            if not name:
                errors.append({"row": i + 1, "message": "Missing customer NAME"})
                sp.rollback()
                continue

            existing = _named(db, Customer, name)
            if existing:
                sp.rollback()
                continue
            # "A:B:C" keeps one level, and the result says so (#638 review)
            _warn_nested_name(warnings, name, sub_customers)

            # A "Customer:Job" list row is a job, not a customer: create the
            # parent if the list didn't (QuickBooks exports parents first,
            # but a partial export may not) and the job under it. Or, when
            # the person importing said so, a sub-customer under it.
            parent_name, job_name = split_customer_job(name)
            if job_name:
                parent = find_customer(db, parent_name)
                if parent and (
                    find_job(db, parent.id, job_name)
                    or find_sub_customer(db, parent.id, job_name)
                ):
                    # already here: a re-import counted it as imported again
                    sp.rollback()
                    continue
                if sub_customers:
                    if not parent:
                        parent = Customer(name=parent_name[:200], is_active=True)
                        db.add(parent)
                        db.flush()
                    sub = Customer(
                        name=job_name[:200],
                        parent_customer_id=parent.id,
                        **_customer_fields(row),
                    )
                    db.add(sub)
                    db.flush()
                else:
                    _customer, _job = resolve_customer_and_job(db, name)
                sp.commit()
                imported += 1
                continue

            cust = Customer(name=name, **_customer_fields(row))
            db.add(cust)
            db.flush()
            sp.commit()
            imported += 1

        except Exception as e:
            sp.rollback()
            errors.append({"row": i + 1, "message": safe_message(e, "IIF import")})

    return {"imported": imported, "errors": errors, "warnings": warnings}


def _vendor_fields(row: dict) -> dict:
    """A VEND row's contact fields, as Vendor takes them. The address lines
    are read by what they say (_address), not by their position: a vendor
    entered street-first had its street taken for the company name."""
    company = _clean(row.get("COMPANYNAME")) or None
    if not company:
        # no company name (a blank Company field in QuickBooks, SlowBooks'
        # own export, an older file): the first line is the company unless
        # it reads as part of the address
        company, row = _owner_line(row)
        a = _address(row, name_first=False)
    else:
        a = _address(row)
    return dict(
        company=company,
        email=row.get("EMAIL", "").strip() or None,
        phone=row.get("PHONE1", "").strip() or None,
        fax=row.get("PHONE2", "").strip() or None,
        address1=a["street1"],
        address2=a["street2"],
        city=a["city"],
        state=a["state"],
        zip=a["zip"],
        **({"country": a["country"]} if a["country"] else {}),
        terms=row.get("TERMS", "").strip() or "Net 30",
        tax_id=row.get("TAXID", "").strip() or None,
        is_active=True,
    )


def import_vendors(db: Session, rows: list) -> dict:
    """Import vendor rows from IIF."""
    imported = 0
    errors = []

    for i, row in enumerate(rows):
        sp = db.begin_nested()
        try:
            name = row.get("NAME", "").strip()[:200]
            if not name:
                errors.append({"row": i + 1, "message": "Missing vendor NAME"})
                sp.rollback()
                continue

            existing = _named(db, Vendor, name)
            if existing:
                sp.rollback()
                continue

            vend = Vendor(name=name, **_vendor_fields(row))
            db.add(vend)
            db.flush()
            sp.commit()
            imported += 1

        except Exception as e:
            sp.rollback()
            errors.append({"row": i + 1, "message": safe_message(e, "IIF import")})

    return {"imported": imported, "errors": errors}


def import_items(db: Session, rows: list) -> dict:
    """Import item rows from IIF."""
    imported = 0
    errors = []

    for i, row in enumerate(rows):
        sp = db.begin_nested()
        try:
            name = row.get("NAME", "").strip()
            if not name:
                errors.append({"row": i + 1, "message": "Missing item NAME"})
                sp.rollback()
                continue

            existing = db.query(Item).filter(Item.name == name).first()
            if existing:
                sp.rollback()
                continue

            iif_type = row.get("INVITEMTYPE", "").strip().upper()
            item_type = IIF_TO_ITEM_TYPE.get(iif_type, ItemType.SERVICE)

            # Resolve income account by name (with fallback)
            income_account_id = None
            acct_name = row.get("ACCNT", "").strip()
            if acct_name:
                acct = _find_account(db, acct_name)
                if acct:
                    income_account_id = acct.id

            taxable = row.get("TAXABLE", "").strip().upper()

            item = Item(
                name=name,
                item_type=item_type,
                description=row.get("DESC", "").strip() or None,
                rate=_parse_decimal(row.get("PRICE", "")),
                income_account_id=income_account_id,
                is_taxable=(taxable == "Y"),
                is_active=True,
                # QuickBooks' discount item takes a negative price (#639)
                allows_negative_price=(iif_type == "DISC"),
            )
            db.add(item)
            db.flush()
            sp.commit()
            imported += 1

        except Exception as e:
            sp.rollback()
            errors.append({"row": i + 1, "message": safe_message(e, "IIF import")})

    return {"imported": imported, "errors": errors}


# The transaction types import_transactions dispatches. A block of any
# other type (GENERAL JOURNAL, CHECK, CREDIT MEMO, TRANSFER, ...) is not
# imported: validation names it and the import counts it, with the block's
# identity, so a mixed file reconciles — parsed blocks = imported +
# duplicates + unsupported + failed (#288: they used to vanish without a
# word). Extend the dispatch and this set together when adding a type.
def _four_places(qty: Decimal, warnings, doc) -> Decimal:
    """A line's quantity is kept to four decimal places (2.23.0, NEW-94);
    a finer one in the file is rounded on the way in, and the result says
    so, since the line's amount is the file's and no longer quantity ×
    price to the last digit."""
    kept = qty.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    if kept != qty and warnings is not None:
        warnings.append(
            f"Document {doc}: quantity {qty} kept as {kept} (quantities are kept "
            "to four decimal places; the line amount is the file's, and its unit "
            "price is set so that quantity × price gives it)"
        )
    return kept


def _unit_price(amount: Decimal, qty: Decimal) -> Decimal:
    """The unit price a line's amount and quantity imply, to the four
    places a rate keeps."""
    return (amount / qty).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


SUPPORTED_TRNS_TYPES = frozenset(
    {
        "INVOICE",
        "PAYMENT",
        "CASH SALE",
        "CASHSALE",
        "SALES RECEIPT",
        "ESTIMATE",
        "BILL",
        "DEPOSIT",
        # the rest of the ledger (#344), as journal-only transactions
        "GENERAL JOURNAL",
        "CHECK",
        "CREDIT CARD",
        "TRANSFER",
        "BILLPMT",
    }
)
SUPPORTED_TRNS_TYPES_SENTENCE = (
    "INVOICE, PAYMENT, CASH SALE, ESTIMATE, BILL, DEPOSIT, CHECK, CREDIT CARD, "
    "TRANSFER, BILLPMT and GENERAL JOURNAL"
)
# What each ledger block becomes here (#344): the source type the register
# and the Journal Entries page know it by.
_LEDGER_BLOCK_SOURCES = {
    "GENERAL JOURNAL": "iif_import",
    "CHECK": "bank_entry",
    "CREDIT CARD": "cc_charge",
    "TRANSFER": "transfer",
    "BILLPMT": "iif_import",
}


def _block_identity(i: int, trns: dict) -> dict:
    """What a person needs to find the block in their file."""
    return {
        "block": i + 1,
        "type": (trns.get("TRNSTYPE") or "").strip().upper(),
        "date": (trns.get("DATE") or "").strip(),
        "docnum": (trns.get("DOCNUM") or "").strip(),
        "name": (trns.get("NAME") or "").strip(),
    }


def _unsupported_warnings(unsupported: list) -> list:
    """One sentence per type, naming the blocks (the first few) and what
    the importer does take, for validation and the import alike."""
    by_type: dict = {}
    for u in unsupported:
        by_type.setdefault(u["type"], []).append(u["block"])
    out = []
    for ttype, blocks in by_type.items():
        shown = ", ".join(str(b) for b in blocks[:6]) + (
            ", …" if len(blocks) > 6 else ""
        )
        out.append(
            f"{len(blocks)} {ttype} block{'s' if len(blocks) != 1 else ''} not imported "
            f"(block{'s' if len(blocks) != 1 else ''} {shown}): the importer takes "
            f"{SUPPORTED_TRNS_TYPES_SENTENCE}. Enter {'them' if len(blocks) != 1 else 'it'} "
            f"by hand, or as journal entries."
        )
    return out


def import_transactions(
    db: Session,
    blocks: list,
    adjusting: bool = False,
    posted_by: str = None,
    sub_customers: bool = False,
) -> dict:
    """Import transaction blocks (TRNS/SPL/ENDTRNS) from IIF.

    Routes by TRNSTYPE: INVOICE, PAYMENT, ESTIMATE, BILL, DEPOSIT,
    CASH SALE (QB's sales receipts). Any other type is counted as
    unsupported, with the block's identity, and reported (#288) —
    extend the dispatch table and SUPPORTED_TRNS_TYPES together when
    adding support.
    """
    counts = {
        "invoices": 0,
        "payments": 0,
        "sales_receipts": 0,
        "estimates": 0,
        "bills": 0,
        "deposits": 0,
        # checks, card charges, transfers, bill payments and journal entries
        # (#344); journal_entries counts the GENERAL JOURNAL ones of those
        "ledger_entries": 0,
        "journal_entries": 0,
        "duplicates_skipped": 0,
        "unsupported": 0,
    }
    errors = []
    warnings = []
    unsupported = []
    seen: dict = {}  # blocks alike within this file (#344)

    for i, block in enumerate(blocks):
        sp = db.begin_nested()
        try:
            trns = block.get("trns", {})
            spls = block.get("spl", [])
            trns_type = trns.get("TRNSTYPE", "").strip().upper()

            if trns_type == "INVOICE":
                result = _import_invoice(db, trns, spls, warnings, sub_customers)
                if result:
                    counts["invoices"] += 1
                    if not result.transaction_id:
                        doc = result.invoice_number or f"block {i+1}"
                        warnings.append(
                            f"Invoice {doc}: imported but journal entry could not be created (account mismatch)"
                        )
                else:
                    # None = this invoice number is already here. Only bills,
                    # deposits and sales receipts were counted, so a
                    # re-import reported "Duplicates skipped 1" for three.
                    counts["duplicates_skipped"] += 1
            elif trns_type == "PAYMENT":
                result = _import_payment(db, trns, spls, sub_customers, warnings)
                if result:
                    counts["payments"] += 1
                    if not result.transaction_id:
                        warnings.append(
                            f"Payment block {i+1}: imported but journal entry could not be created (account mismatch)"
                        )
                else:
                    counts["duplicates_skipped"] += 1
            elif trns_type in ("CASH SALE", "CASHSALE", "SALES RECEIPT"):
                if not trns.get("NAME", "").strip():
                    warnings.append(
                        f"Sales receipt block {i + 1}: no customer name; "
                        f"assigned to '{WALK_IN_CUSTOMER_NAME}'"
                    )
                result = _import_cash_sale(db, trns, spls, warnings, sub_customers)
                if result:
                    counts["sales_receipts"] += 1
                    if not result.transaction_id:
                        doc = result.invoice_number or f"block {i+1}"
                        warnings.append(
                            f"Sales receipt {doc}: imported but journal entry could not be created (account mismatch)"
                        )
                else:
                    counts["duplicates_skipped"] += 1
            elif trns_type == "ESTIMATE":
                result = _import_estimate(db, trns, spls, warnings, sub_customers)
                if result:
                    counts["estimates"] += 1
                else:
                    counts["duplicates_skipped"] += 1
            elif trns_type == "BILL":
                result = _import_bill(db, trns, spls, warnings)
                if result:
                    counts["bills"] += 1
                else:
                    # None = (vendor, bill_number) already imported —
                    # a deliberate dedup hit, not a silent drop.
                    counts["duplicates_skipped"] += 1
            elif trns_type in _LEDGER_BLOCK_SOURCES:
                result = _import_ledger_block(
                    db, trns_type, trns, spls, warnings, adjusting, posted_by, seen
                )
                if result is not None:
                    counts["ledger_entries"] += 1
                    if trns_type == "GENERAL JOURNAL":
                        counts["journal_entries"] += 1
                else:
                    counts["duplicates_skipped"] += 1
            elif trns_type == "DEPOSIT":
                result = _import_deposit(db, trns, spls, warnings, seen)
                if result:
                    counts["deposits"] += 1
                else:
                    counts["duplicates_skipped"] += 1
            else:
                # Not a type the importer takes: counted and named, never
                # dropped without a word (#288)
                counts["unsupported"] += 1
                unsupported.append(_block_identity(i, trns))
            sp.commit()

        except Exception as e:
            sp.rollback()
            errors.append(
                {
                    "row": i + 1,
                    "message": f"Transaction block {i + 1}: "
                    + safe_message(e, "IIF import"),
                }
            )

    warnings.extend(_unsupported_warnings(unsupported))
    return {
        "imported": counts,
        "errors": errors,
        "warnings": warnings,
        "unsupported": unsupported,
    }


def _class_for(db: Session, name: str, warnings=None):
    """A class by the name a file gives it: exact, then case-insensitive,
    never fuzzy. A name the books do not have is created, as a customer, a
    vendor or a job named in a file is, and the result says so (2.23.1,
    #308: the import refused the block instead, and a file whose entities
    are its classes arrived with no coding or none at all)."""
    from app.services.classes_service import resolve_class_id

    name = (name or "").strip()
    if not name:
        return None
    class_id = resolve_class_id(db, name)
    if class_id is not None:
        return class_id
    if len(name) > _CLASS_NAME_MAX:
        raise DataProblem(
            f"class '{name}' is over the {_CLASS_NAME_MAX}-character limit; "
            "shorten it in the file or create it under Settings → Classes first"
        )
    row = TxnClass(name=name)
    db.add(row)
    db.flush()
    if warnings is not None:
        warnings.append(
            f"Class '{name}' is named in the file and was not in your books: created"
        )
    return row.id


def _block_classes(db: Session, trns: dict, spls: list, warnings=None):
    """The header class and each split row's class for a block (2.23.1,
    #308). The header is the TRNS row's CLASS, else the one class every
    split row shares, else none; a split row keeps its own CLASS, else the
    header's. A block whose lines belong to two classes imports with each
    line under its own, as the forms allow since 2.22.0; it was refused."""
    line_names = [(spl.get("CLASS") or "").strip() for spl in spls]
    header_name = (trns.get("CLASS") or "").strip()
    if not header_name:
        shared = {n for n in line_names if n}
        header_name = shared.pop() if len(shared) == 1 else ""
    header = _class_for(db, header_name, warnings)
    lines = [_class_for(db, n, warnings) if n else header for n in line_names]
    return header, lines


def _validate_block_balance(trns_type: str, trns: dict, spls: list) -> Decimal:
    """Sum-to-zero check shared by BILL and DEPOSIT.

    Returns the parsed TRNS amount (raw, sign-preserving) so callers
    don't have to parse it twice. Raises ValueError if the block doesn't
    balance to within 1 cent — an unbalanced block usually means a
    hand-edited IIF where the user dropped a line.
    """
    trns_amt = _parse_decimal(trns.get("AMOUNT", ""))
    spl_total = sum((_parse_decimal(s.get("AMOUNT", "")) for s in spls), Decimal("0"))
    residual = trns_amt + spl_total
    if abs(residual) > Decimal("0.01"):
        raise DataProblem(
            f"{trns_type} block does not sum to zero "
            f"(TRNS={trns_amt}, SPL total={spl_total}, residual={residual}). "
            f"Standard QB convention: TRNS and SPL amounts carry opposite signs."
        )
    return trns_amt


def _import_bill(db: Session, trns: dict, spls: list, warnings=None) -> Bill:
    """Create a Bill from IIF TRNS/SPL data.

    QB IIF BILL convention: TRNS.AMOUNT is negative on the AP account,
    each SPL.AMOUNT is positive on the expense account; together they
    sum to zero.

    Missing vendors and accounts SURFACE as errors rather than
    auto-create — re-running the import after fixing the config is
    preferred over silently creating unmatched-vendor bills the user
    then has to clean up. (Deliberately stricter than _import_invoice's
    auto-create-customer behavior: bills post expenses.)

    Returns the created Bill, or None when the (vendor, bill_number)
    pair was already imported (idempotent re-runs).
    """
    trns_amt = _validate_block_balance("BILL", trns, spls)

    vendor_name = trns.get("NAME", "").strip()
    if not vendor_name:
        raise DataProblem("BILL: missing vendor NAME on TRNS line")
    vendor = _named(db, Vendor, vendor_name)
    if not vendor:
        raise DataProblem(
            f"BILL: vendor '{vendor_name}' not found. Add the vendor in "
            f"Vendors first, or correct the NAME in the IIF file."
        )

    ap_acct_name = trns.get("ACCNT", "").strip()
    if not ap_acct_name:
        raise DataProblem(
            f"BILL ({vendor_name}): missing AP account ACCNT on TRNS line"
        )
    ap_account = _find_account(db, ap_acct_name)
    if not ap_account:
        raise DataProblem(
            f"BILL ({vendor_name}): AP account '{ap_acct_name}' not found. "
            f"Add the account in the chart of accounts first."
        )

    doc_num = trns.get("DOCNUM", "").strip()
    if not doc_num:
        raise DataProblem(
            f"BILL ({vendor_name}): missing DOCNUM (bill_number is required)"
        )

    # Idempotent dedup: same (vendor, bill_number) pair.
    existing = (
        db.query(Bill)
        .filter(Bill.vendor_id == vendor.id, Bill.bill_number == doc_num)
        .first()
    )
    if existing:
        return None

    # Resolve all SPL expense accounts up front. Doing this BEFORE any
    # db.add() means a partial parse (one of three SPLs has a missing
    # account) raises cleanly without a half-created Bill row.
    block_class_id, line_classes = _block_classes(db, trns, spls, warnings)
    spl_resolved = []
    for spl in spls:
        spl_acct_name = spl.get("ACCNT", "").strip()
        if not spl_acct_name:
            raise DataProblem(f"BILL {doc_num}: SPL line missing ACCNT")
        spl_acct = _find_account(db, spl_acct_name)
        if not spl_acct:
            raise DataProblem(
                f"BILL {doc_num}: expense account '{spl_acct_name}' not found"
            )
        spl_amount = _parse_decimal(spl.get("AMOUNT", ""))
        spl_resolved.append((spl, spl_acct, spl_amount))

    bill_date = _parse_iif_date(trns.get("DATE", "")) or date.today()
    due_date = _parse_iif_date(trns.get("DUEDATE", ""))
    total = _q(abs(trns_amt))

    bill = Bill(
        bill_number=doc_num,
        vendor_id=vendor.id,
        date=bill_date,
        due_date=due_date,
        terms=trns.get("TERMS", "").strip() or "Net 30",
        status=BillStatus.UNPAID,
        subtotal=total,
        tax_rate=Decimal("0"),
        tax_amount=Decimal("0"),
        total=total,
        balance_due=total,
        notes=trns.get("MEMO", "").strip() or None,
        class_id=block_class_id,
    )
    db.add(bill)
    db.flush()

    journal_lines = []
    for i, (spl, spl_acct, spl_amount) in enumerate(spl_resolved):
        amt = _q(abs(spl_amount))
        memo = spl.get("MEMO", "").strip() or None
        db.add(
            BillLine(
                bill_id=bill.id,
                account_id=spl_acct.id,
                description=memo,
                quantity=Decimal("1"),
                rate=amt,
                amount=amt,
                class_id=line_classes[i],
            )
        )
        if amt > 0:
            journal_lines.append(
                {
                    "account_id": spl_acct.id,
                    "debit": amt,
                    "credit": Decimal("0"),
                    "description": memo or f"Bill {doc_num}",
                    "class_id": line_classes[i],
                }
            )

    if journal_lines and total > 0:
        journal_lines.append(
            {
                "account_id": ap_account.id,
                "debit": Decimal("0"),
                "credit": total,
                "description": f"Bill {doc_num} - {vendor_name}",
            }
        )
        txn = create_journal_entry(
            db,
            bill_date,
            f"IIF Import — Bill {doc_num} - {vendor_name}",
            journal_lines,
            source_type="bill",
            source_id=bill.id,
            class_id=block_class_id,
        )
        bill.transaction_id = txn.id

    db.flush()
    return bill


def _same_entries(db: Session, entry_date, lines: list, reference: str = "") -> int:
    """How many entries already on this day have exactly these lines
    (account and amounts, any source). A file exported here and brought
    back, or uploaded twice, posts nothing twice (#344); a DOCNUM, when the
    block has one, must match the entry's reference, except that an entry
    with no reference of its own counts (a bill payment's posting keeps its
    check number on the payment, not on the journal)."""
    wanted = sorted(
        (ln["account_id"], _q(ln["debit"]), _q(ln["credit"])) for ln in lines
    )
    found = 0
    for txn in db.query(Transaction).filter(Transaction.date == entry_date).all():
        if reference and (txn.reference or "") not in ("", reference):
            continue
        have = sorted(
            (ln.account_id, _q(ln.debit or 0), _q(ln.credit or 0)) for ln in txn.lines
        )
        if have == wanted:
            found += 1
    return found


def _block_key(entry_date, lines: list, reference: str = "") -> tuple:
    """What tells one block from another within a file: two genuinely
    identical blocks (two checks alike on one day) both post, because the
    second is the second of its kind and only one is here yet."""
    return (
        entry_date,
        reference or "",
        tuple(
            sorted(
                (ln["account_id"], _q(ln["debit"]), _q(ln["credit"])) for ln in lines
            )
        ),
    )


def _import_ledger_block(
    db: Session,
    trns_type: str,
    trns: dict,
    spls: list,
    warnings=None,
    adjusting: bool = False,
    posted_by: str = None,
    seen: dict = None,
) -> Transaction:
    """A GENERAL JOURNAL, CHECK, CREDIT CARD, TRANSFER or BILLPMT block as
    the journal-only transaction it is here (#344): the TRNS row and each
    SPL row one line each, a positive AMOUNT a debit and a negative one a
    credit; the block must sum to zero. DOCNUM is the entry's reference.
    A block already here (same day, same lines) posts nothing twice.

    A BILLPMT comes in as a journal entry on the bank and Accounts Payable
    with the vendor named: the bills it paid stay open here, since the
    file does not say which they were (the warning says so)."""
    _validate_block_balance(trns_type, trns, spls)
    rows = [trns] + list(spls)
    entry_date = _parse_iif_date(trns.get("DATE", "")) or date.today()
    doc_num = trns.get("DOCNUM", "").strip()
    label = f"{trns_type} {doc_num or entry_date.isoformat()}"
    resolved = []
    for row in rows:
        acct_name = row.get("ACCNT", "").strip()
        if not acct_name:
            raise DataProblem(f"{label}: a line has no ACCNT")
        acct = _find_account(db, acct_name)
        if not acct:
            raise DataProblem(
                f"{label}: account '{acct_name}' not found. Add the account in "
                "the chart of accounts first."
            )
        resolved.append((row, acct, _parse_decimal(row.get("AMOUNT", ""))))
    block_class_id, line_classes = _block_classes(db, trns, spls, warnings)
    memo = trns.get("MEMO", "").strip()
    name = trns.get("NAME", "").strip()
    description = memo or name or trns_type.title()
    lines = []
    payees: list = []
    for i, (row, acct, amount) in enumerate(resolved):
        if amount == 0:
            continue
        line = {
            "account_id": acct.id,
            "debit": _q(amount) if amount > 0 else Decimal("0"),
            "credit": _q(-amount) if amount < 0 else Decimal("0"),
            "description": row.get("MEMO", "").strip() or description,
            "class_id": block_class_id if i == 0 else line_classes[i - 1],
        }
        # A line on A/R or A/P names its customer or vendor in QuickBooks
        # (#897): kept, so the aging and the balance read it as theirs.
        named = _control_line_party(db, acct, row.get("NAME", "").strip() or name)
        if named is not None:
            kind, party = named
            if kind == "customer":
                line["customer_id"] = party.id
            else:
                payees.append(party)
        lines.append(line)
    if len(lines) < 2:
        raise DataProblem(f"{label}: an entry needs two lines or more")
    key = _block_key(entry_date, lines, doc_num)
    nth = (seen or {}).get(key, 0) + 1
    if seen is not None:
        seen[key] = nth
    if _same_entries(db, entry_date, lines, doc_num) >= nth:
        return None
    source_type = _LEDGER_BLOCK_SOURCES[trns_type]
    if trns_type == "BILLPMT" and warnings is not None:
        warnings.append(
            f"{label}{' to ' + name if name else ''}: posted as a journal entry "
            "on the bank account and Accounts Payable; the bills it paid stay "
            "open here, since an IIF bill payment does not say which they were."
        )
    txn = create_journal_entry(
        db,
        entry_date,
        (
            (f"{name} — " if name and memo else "") + description
            if trns_type != "GENERAL JOURNAL"
            else f"IIF Import — {description}"
        ),
        lines,
        source_type=source_type,
        reference=doc_num or None,
        class_id=block_class_id,
        is_adjusting=adjusting and trns_type == "GENERAL JOURNAL",
        posted_by=posted_by,
    )
    vendors = {v.id: v for v in payees}
    if len(vendors) == 1:
        txn.vendor_id = next(iter(vendors))
    elif len(vendors) > 1 and warnings is not None:
        warnings.append(
            f"{label}: its Accounts Payable lines name {len(vendors)} vendors; "
            "an entry here keeps one, so they were left unnamed. Books Check "
            "lists them; move each to a bill."
        )
    db.flush()
    return txn


def _control_line_party(db: Session, acct, name: str):
    """("customer", Customer) for a line on Accounts Receivable whose NAME
    is a customer here, ("vendor", Vendor) for one on Accounts Payable whose
    NAME is a vendor; None otherwise (#897)."""
    from app.services.control_accounts import (
        PAYABLE,
        RECEIVABLE,
        is_receivable_or_payable,
    )

    which = is_receivable_or_payable(acct)
    if which is None or not name:
        return None
    if which == RECEIVABLE:
        customer = _named(db, Customer, name)
        if customer is None and ":" in name:
            customer, _job = resolve_customer_and_job(db, name, create=False)
        return ("customer", customer) if customer is not None else None
    if which == PAYABLE:
        vendor = _named(db, Vendor, name)
        return ("vendor", vendor) if vendor is not None else None
    return None


def _import_deposit(
    db: Session, trns: dict, spls: list, warnings=None, seen: dict = None
) -> Transaction:
    """Create a deposit (journal-only Transaction) from IIF TRNS/SPL.

    QB IIF DEPOSIT convention: TRNS.AMOUNT positive on the bank account,
    each SPL.AMOUNT negative on the income/source account; together they
    sum to zero. Sign convention is the inverse of BILL.

    There is no Deposit model — deposits are journal-only Transactions
    with source_type='deposit', matching what the manual Make Deposits
    route produces. The IIF DOCNUM lands in Transaction.reference so
    re-imports dedupe correctly.

    Returns the created Transaction, or None when an existing deposit
    with matching (date, reference) already exists.
    """
    trns_amt = _validate_block_balance("DEPOSIT", trns, spls)

    bank_acct_name = trns.get("ACCNT", "").strip()
    if not bank_acct_name:
        raise DataProblem("DEPOSIT: missing bank account ACCNT on TRNS line")
    bank_acct = _find_account(db, bank_acct_name)
    if not bank_acct:
        raise DataProblem(
            f"DEPOSIT: bank account '{bank_acct_name}' not found. "
            f"Add the account in the chart of accounts first."
        )

    doc_num = trns.get("DOCNUM", "").strip()
    deposit_date = _parse_iif_date(trns.get("DATE", "")) or date.today()
    total = _q(abs(trns_amt))

    # Idempotent dedup keyed on (date, reference) when DOCNUM is set.
    # Without a DOCNUM, deposits aren't dedupable (you can legitimately
    # have two deposits of the same amount on the same day from
    # different sources), so re-runs without DOCNUM will double-import.
    if doc_num:
        existing = (
            db.query(Transaction)
            .filter(
                Transaction.source_type == "deposit",
                Transaction.reference == doc_num,
                Transaction.date == deposit_date,
            )
            .first()
        )
        if existing:
            return None

    spl_resolved = []
    for spl in spls:
        spl_acct_name = spl.get("ACCNT", "").strip()
        if not spl_acct_name:
            raise DataProblem(
                f"DEPOSIT {doc_num or bank_acct_name}: SPL line missing ACCNT"
            )
        spl_acct = _find_account(db, spl_acct_name)
        if not spl_acct:
            raise DataProblem(
                f"DEPOSIT {doc_num or bank_acct_name}: source account "
                f"'{spl_acct_name}' not found"
            )
        spl_amount = _parse_decimal(spl.get("AMOUNT", ""))
        spl_resolved.append((spl, spl_acct, spl_amount))

    block_class_id, line_classes = _block_classes(db, trns, spls, warnings)

    memo = trns.get("MEMO", "").strip()
    description = memo or f"Deposit to {bank_acct.name}"

    journal_lines = [
        {
            "account_id": bank_acct.id,
            "debit": total,
            "credit": Decimal("0"),
            "description": description,
        }
    ]
    for i, (spl, spl_acct, spl_amount) in enumerate(spl_resolved):
        spl_memo = spl.get("MEMO", "").strip() or None
        journal_lines.append(
            {
                "account_id": spl_acct.id,
                "debit": Decimal("0"),
                "credit": _q(abs(spl_amount)),
                "description": spl_memo or description,
                "class_id": line_classes[i],
            }
        )

    # without a DOCNUM, a deposit already here with these lines (a register
    # deposit exported from these books, #344) posts nothing twice
    if not doc_num:
        key = _block_key(deposit_date, journal_lines)
        nth = (seen or {}).get(key, 0) + 1
        if seen is not None:
            seen[key] = nth
        if _same_entries(db, deposit_date, journal_lines) >= nth:
            return None
    txn = create_journal_entry(
        db,
        deposit_date,
        f"IIF Import — {description}",
        journal_lines,
        source_type="deposit",
        reference=doc_num or None,
        class_id=block_class_id,
    )
    db.flush()
    return txn


def _import_invoice(
    db: Session, trns: dict, spls: list, warnings=None, sub_customers: bool = False
) -> Invoice:
    """Create an Invoice from IIF TRNS/SPL data.

    Convention assumed: TRNS.AMOUNT is positive (AR debit = invoice total), each
    SPL.AMOUNT is negative (the offsetting credit to income / sales-tax). This
    matches a standard QuickBooks invoice export. The abs() calls below are
    safe for that convention. Mixed-sign SPL rows (e.g. a positive "discount"
    line that reduces the invoice total) are NOT correctly handled: they would
    inflate the subtotal and trip the balance check, causing the journal to
    fall back to default_income_id. Handling discount lines requires sign-
    preserving parsing + test IIFs — separate work.
    """
    doc_num = trns.get("DOCNUM", "").strip()

    # Skip if invoice number already exists
    if doc_num:
        existing = db.query(Invoice).filter(Invoice.invoice_number == doc_num).first()
        if existing:
            return None

    # Resolve customer
    cust_name = trns.get("NAME", "").strip()[:200]
    if not cust_name:
        # A TRNS row with no NAME cannot anchor an AR document, and auto-
        # creating a Customer(name="") plants a record that is invisible in
        # list views and unsearchable — the API refuses blank names since
        # 6c82e9a, so the importer must not sneak them in the back door.
        # Said, not dropped: None means "already imported" to the caller.
        raise DataProblem(
            f"INVOICE {doc_num or '(no number)'}: missing customer NAME on TRNS line"
        )
    # QuickBooks' NAME is the "Customer:Job" path — the job part becomes a
    # Job under the customer (created on first sight), and the invoice is
    # tagged to it so job costing survives the migration; or a sub-customer
    # (#638) when the list made one, or the import was told to.
    _warn_nested_name(warnings, cust_name, sub_customers)
    customer, job = resolve_customer_and_job(db, cust_name, sub_customers=sub_customers)

    inv_date = _parse_iif_date(trns.get("DATE", ""))
    due_date = _parse_iif_date(trns.get("DUEDATE", ""))
    total = abs(_parse_decimal(trns.get("AMOUNT", "")))

    # the entity coding: the header's class and each split row's (#308)
    header_class_id, line_classes = _block_classes(db, trns, spls, warnings)
    invoice = Invoice(
        job_id=job.id if job else None,
        invoice_number=doc_num or None,
        customer_id=customer.id,
        date=inv_date or date.today(),
        due_date=due_date or inv_date or date.today(),
        terms=trns.get("TERMS", "").strip() or "Net 30",
        status=InvoiceStatus.SENT,
        subtotal=Decimal("0"),
        tax_rate=Decimal("0"),
        tax_amount=Decimal("0"),
        total=total,
        balance_due=total,
        class_id=header_class_id,
    )
    db.add(invoice)
    db.flush()

    # Process SPL lines as invoice line items
    subtotal = Decimal("0")
    tax_total = Decimal("0")
    line_order = 0

    for spl_index, spl in enumerate(spls):
        acct_name = spl.get("ACCNT", "").strip()
        # Quantize each SPL amount to 2dp before accumulating so the stored
        # subtotal matches sum(line.amount). QB Pro fuel-surcharge / per-unit
        # exports sometimes emit sub-cent AMOUNT values that drift otherwise.
        spl_amount = _q(abs(_parse_decimal(spl.get("AMOUNT", ""))))
        memo = spl.get("MEMO", "").strip()

        # Tax split
        if "tax" in acct_name.lower():
            tax_total += spl_amount
            continue

        # Resolve item by name if available
        item_id = None
        item_name = spl.get("INVITEM", "").strip()
        if item_name:
            item = db.query(Item).filter(Item.name == item_name).first()
            if item:
                item_id = item.id

        qty_raw = abs(_parse_decimal(spl.get("QNTY", ""))) or Decimal("1")
        qty = _four_places(qty_raw, warnings, doc_num)
        rate = abs(_parse_decimal(spl.get("PRICE", "")))
        if (rate == 0 or qty != qty_raw) and qty > 0:
            # no price in the file, or the quantity was rounded: the price
            # follows the file's amount, so quantity × price is the amount
            # an edit would work out (2.23.0 gate, NEW-95)
            rate = _unit_price(spl_amount, qty)

        line = InvoiceLine(
            invoice_id=invoice.id,
            item_id=item_id,
            description=memo or None,
            quantity=qty,
            rate=rate,
            amount=spl_amount,
            # the split row's TAXABLE (N on a line the export marked so);
            # blank is taxable, as QuickBooks reads it (2.23.0 gate, W-3)
            is_taxable=spl.get("TAXABLE", "").strip().upper() != "N",
            line_order=line_order,
            class_id=line_classes[spl_index],
        )
        db.add(line)
        subtotal += spl_amount
        line_order += 1

    invoice.subtotal = subtotal
    invoice.tax_amount = tax_total
    invoice.total = subtotal + tax_total
    invoice.balance_due = invoice.total

    # Create journal entry
    ar_id = get_ar_account_id(db)
    unmatched_accounts = []
    if ar_id and subtotal > 0:
        journal_lines = [
            {
                "account_id": ar_id,
                "debit": invoice.total,
                "credit": Decimal("0"),
                "description": f"Invoice {doc_num}",
                "class_id": header_class_id,
            },
        ]

        # Find income account for credit side
        for spl_index, spl in enumerate(spls):
            acct_name = spl.get("ACCNT", "").strip()
            # Quantize to match the per-line amount written above; otherwise
            # the JE credits could land a cent off the AR debit when stored.
            spl_amount = _q(abs(_parse_decimal(spl.get("AMOUNT", ""))))
            if spl_amount == 0:
                continue
            acct = _find_account(db, acct_name)
            if acct:
                journal_lines.append(
                    {
                        "account_id": acct.id,
                        "debit": Decimal("0"),
                        "credit": spl_amount,
                        "description": f"Invoice {doc_num}",
                        "class_id": line_classes[spl_index],
                    }
                )
            else:
                unmatched_accounts.append(acct_name)

        # Only post if balanced
        total_dr = sum(Decimal(str(line["debit"])) for line in journal_lines)
        total_cr = sum(Decimal(str(line["credit"])) for line in journal_lines)
        if total_dr == total_cr and total_dr > 0:
            txn = create_journal_entry(
                db,
                invoice.date,
                f"IIF Import — Invoice {doc_num}",
                journal_lines,
                source_type="invoice",
                job_id=invoice.job_id,
                source_id=invoice.id,
                class_id=header_class_id,
            )
            invoice.transaction_id = txn.id
        elif total_dr != total_cr:
            # Journal unbalanced because account(s) not found — use default income
            default_income_id = get_default_income_account_id(db)
            if default_income_id:
                shortfall = total_dr - total_cr
                journal_lines.append(
                    {
                        "account_id": default_income_id,
                        "debit": Decimal("0"),
                        "credit": shortfall,
                        "description": f"Invoice {doc_num} (unmatched: {', '.join(unmatched_accounts)})",
                    }
                )
                txn = create_journal_entry(
                    db,
                    invoice.date,
                    f"IIF Import — Invoice {doc_num}",
                    journal_lines,
                    source_type="invoice",
                    job_id=invoice.job_id,
                    source_id=invoice.id,
                    class_id=header_class_id,
                )
                invoice.transaction_id = txn.id

    db.flush()
    # Phase 11 (audit fix): IIF-imported invoices must also move inventory
    # for any inventory-tracked line item. Without this, bulk historical
    # import leaves a phantom COGS gap.
    db.refresh(invoice)
    from app.services.inventory_hooks import post_sale_for_invoice

    post_sale_for_invoice(db, invoice, txn_date=invoice.date)
    return invoice


def _import_payment(
    db: Session, trns: dict, spls: list, sub_customers: bool = False, warnings=None
) -> Payment:
    """Create a Payment from IIF TRNS/SPL data."""
    ref = trns.get("DOCNUM", "").strip()

    # Duplicate detection: match on customer + date + amount + reference
    cust_name = trns.get("NAME", "").strip()
    pmt_date = _parse_iif_date(trns.get("DATE", ""))
    pmt_amount = abs(_parse_decimal(trns.get("AMOUNT", "")))
    existing_q = (
        db.query(Payment)
        .join(Customer)
        .filter(
            # exact, or in any case (SQLite's lower() folds ASCII only, so
            # "CAFÉ" must still match itself exactly); a bare name is a
            # top-level customer, never a sub-customer sharing it (#638)
            or_(
                Customer.name == cust_name,
                func.lower(Customer.name) == cust_name.lower(),
            ),
            Customer.parent_customer_id.is_(None),
            Payment.date == (pmt_date or date.today()),
            Payment.amount == pmt_amount,
        )
    )
    if ref:
        existing_q = existing_q.filter(Payment.reference == ref)
    if existing_q.first():
        return None

    # Resolve customer ("Customer:Job" resolves to the customer; a payment
    # is not job-costed — the invoice it pays already is)
    customer, _job = resolve_customer_and_job(
        db, cust_name, create=False, sub_customers=sub_customers
    )
    if not customer:
        # Said, not dropped (2.18.1 gate): the payment used to vanish with
        # nothing in the result. None means "already imported" to the caller.
        if not cust_name:
            raise DataProblem(
                f"PAYMENT {ref or '(no number)'}: missing customer NAME on TRNS line"
            )
        raise DataProblem(
            f"PAYMENT {ref or '(no number)'}: customer '{cust_name}' not found. "
            f"Import the customer list first, or correct the NAME in the IIF file."
        )

    pmt_date = _parse_iif_date(trns.get("DATE", ""))
    amount = abs(_parse_decimal(trns.get("AMOUNT", "")))

    # Resolve deposit account (with fallback to well-known names and Undeposited Funds)
    deposit_acct_name = trns.get("ACCNT", "").strip()
    deposit_acct = _find_account(db, deposit_acct_name)
    if not deposit_acct:
        # Last resort: use Undeposited Funds
        from app.services.accounting import get_undeposited_funds_id

        uf_id = get_undeposited_funds_id(db)
        if uf_id:
            deposit_acct = db.query(Account).filter(Account.id == uf_id).first()

    # the payment's class (#686): the TRNS row's CLASS, else the one its
    # split rows share, as the export writes it
    class_id, _line_classes = _block_classes(db, trns, spls, warnings)
    payment = Payment(
        customer_id=customer.id,
        date=pmt_date or date.today(),
        amount=amount,
        reference=ref or None,
        deposit_to_account_id=deposit_acct.id if deposit_acct else None,
        class_id=class_id,
    )
    db.add(payment)
    db.flush()

    # Create allocations from SPL lines
    for spl in spls:
        doc_num = spl.get("DOCNUM", "").strip()
        if doc_num:
            invoice = (
                db.query(Invoice).filter(Invoice.invoice_number == doc_num).first()
            )
            if invoice:
                alloc_amount = abs(_parse_decimal(spl.get("AMOUNT", "")))
                alloc = PaymentAllocation(
                    payment_id=payment.id,
                    invoice_id=invoice.id,
                    amount=alloc_amount or amount,
                )
                db.add(alloc)

                # Update invoice status
                invoice.amount_paid = (invoice.amount_paid or Decimal("0")) + (
                    alloc_amount or amount
                )
                invoice.balance_due = invoice.total - invoice.amount_paid
                if invoice.balance_due <= 0:
                    invoice.status = InvoiceStatus.PAID
                elif invoice.amount_paid > 0:
                    invoice.status = InvoiceStatus.PARTIAL

    # Create journal entry
    ar_id = get_ar_account_id(db)
    if ar_id and deposit_acct and amount > 0:
        journal_lines = [
            {
                "account_id": deposit_acct.id,
                "debit": amount,
                "credit": Decimal("0"),
                "description": f"Payment from {cust_name}",
                "class_id": class_id,
            },
            {
                "account_id": ar_id,
                "debit": Decimal("0"),
                "credit": amount,
                "description": f"Payment from {cust_name}",
                "class_id": class_id,
            },
        ]
        txn = create_journal_entry(
            db,
            payment.date,
            f"IIF Import — Payment from {cust_name}",
            journal_lines,
            source_type="payment",
            source_id=payment.id,
        )
        payment.transaction_id = txn.id

    db.flush()
    return payment


# QB allows sales receipts with a blank Customer:Job (counter sales); an
# Invoice row can't. Blank-name CASH SALE blocks land on this named bucket
# customer — a real, visible record, unlike the blank-name auto-creates
# the importer refuses elsewhere.
WALK_IN_CUSTOMER_NAME = "Walk-In Customer"


def _import_cash_sale(
    db: Session, trns: dict, spls: list, warnings=None, sub_customers: bool = False
) -> Invoice:
    """Create a paid invoice + payment from an IIF CASH SALE block.

    QB writes sales receipts as TRNSTYPE "CASH SALE": the TRNS line debits
    the deposit account (bank / Undeposited Funds) where an INVOICE block
    would debit A/R, and SPL lines credit income/tax exactly like an
    invoice. Imported as an invoice flagged is_sales_receipt plus a
    same-day payment for the full total — the same pair of documents the
    Enter Sales Receipts screen produces, so void/report behavior matches.
    """
    trns = dict(trns)
    if not trns.get("NAME", "").strip():
        trns["NAME"] = WALK_IN_CUSTOMER_NAME
    if not trns.get("TERMS", "").strip():
        trns["TERMS"] = "Due on Receipt"

    if not trns.get("DOCNUM", "").strip():
        # POS receipts are often unnumbered. Dedup on customer + date +
        # amount (the DOCNUM-less analogue of _import_payment's check),
        # then let the numbering service assign the next number.
        cust_name = trns.get("NAME", "").strip()[:200]
        sale_date = _parse_iif_date(trns.get("DATE", "")) or date.today()
        total = abs(_parse_decimal(trns.get("AMOUNT", "")))
        existing = (
            db.query(Invoice)
            .join(Customer, Invoice.customer_id == Customer.id)
            .filter(
                or_(
                    Customer.name == cust_name,
                    func.lower(Customer.name) == cust_name.lower(),
                ),
                # a bare name is a top-level customer (#638)
                Customer.parent_customer_id.is_(None),
                Invoice.date == sale_date,
                Invoice.total == total,
                Invoice.is_sales_receipt.is_(True),
            )
            .first()
        )
        if existing:
            return None
        from app.services.numbering import next_invoice_number

        trns["DOCNUM"] = next_invoice_number(db)

    invoice = _import_invoice(db, trns, spls, warnings, sub_customers)
    if invoice is None:
        return None
    invoice.is_sales_receipt = True

    # Deposit side: TRNS.ACCNT is the bank / Undeposited Funds account the
    # receipt deposited to. Same fallback chain as _import_payment.
    deposit_acct = _find_account(db, trns.get("ACCNT", "").strip())
    if not deposit_acct:
        from app.services.accounting import get_undeposited_funds_id

        uf_id = get_undeposited_funds_id(db)
        if uf_id:
            deposit_acct = db.query(Account).filter(Account.id == uf_id).first()

    total = Decimal(str(invoice.total))
    payment = Payment(
        customer_id=invoice.customer_id,
        date=invoice.date,
        amount=total,
        method=trns.get("PAYMETH", "").strip() or None,
        reference=invoice.invoice_number,
        deposit_to_account_id=deposit_acct.id if deposit_acct else None,
    )
    db.add(payment)
    db.flush()
    db.add(
        PaymentAllocation(payment_id=payment.id, invoice_id=invoice.id, amount=total)
    )
    invoice.amount_paid = total
    invoice.balance_due = Decimal("0")
    invoice.status = InvoiceStatus.PAID

    # Payment journal: DR deposit account / CR A/R, clearing the A/R debit
    # _import_invoice posted — the ledger nets to cash + income, matching
    # the app's own sales-receipt flow.
    ar_id = get_ar_account_id(db)
    if ar_id and deposit_acct and total > 0:
        journal_lines = [
            {
                "account_id": deposit_acct.id,
                "debit": total,
                "credit": Decimal("0"),
                "description": f"Sales receipt {invoice.invoice_number}",
            },
            {
                "account_id": ar_id,
                "debit": Decimal("0"),
                "credit": total,
                "description": f"Sales receipt {invoice.invoice_number}",
            },
        ]
        txn = create_journal_entry(
            db,
            invoice.date,
            f"IIF Import — Sales receipt {invoice.invoice_number}",
            journal_lines,
            source_type="payment",
            source_id=payment.id,
        )
        payment.transaction_id = txn.id

    db.flush()
    return invoice


def _import_estimate(
    db: Session, trns: dict, spls: list, warnings=None, sub_customers: bool = False
) -> Estimate:
    """Create an Estimate from IIF TRNS/SPL data."""
    doc_num = trns.get("DOCNUM", "").strip()

    if doc_num:
        existing = (
            db.query(Estimate).filter(Estimate.estimate_number == doc_num).first()
        )
        if existing:
            return None

    cust_name = trns.get("NAME", "").strip()[:200]
    if not cust_name:
        # A TRNS row with no NAME cannot anchor an AR document (see
        # _import_invoice); said, not dropped.
        raise DataProblem(
            f"ESTIMATE {doc_num or '(no number)'}: missing customer NAME on TRNS line"
        )
    _warn_nested_name(warnings, cust_name, sub_customers)
    customer, job = resolve_customer_and_job(db, cust_name, sub_customers=sub_customers)

    est_date = _parse_iif_date(trns.get("DATE", ""))
    total = abs(_parse_decimal(trns.get("AMOUNT", "")))

    # an estimate takes the document's class; its lines carry none
    header_class_id, _line_classes = _block_classes(db, trns, spls, warnings)
    estimate = Estimate(
        job_id=job.id if job else None,
        estimate_number=doc_num or None,
        customer_id=customer.id,
        date=est_date or date.today(),
        status=EstimateStatus.PENDING,
        subtotal=Decimal("0"),
        tax_rate=Decimal("0"),
        tax_amount=Decimal("0"),
        total=total,
        class_id=header_class_id,
    )
    db.add(estimate)
    db.flush()

    subtotal = Decimal("0")
    tax_total = Decimal("0")
    line_order = 0

    for spl_index, spl in enumerate(spls):
        acct_name = spl.get("ACCNT", "").strip()
        # Same per-line quantization the invoice import uses; keeps stored
        # subtotal aligned with sum(line.amount) when the source IIF has
        # sub-cent AMOUNT values.
        spl_amount = _q(abs(_parse_decimal(spl.get("AMOUNT", ""))))
        memo = spl.get("MEMO", "").strip()

        if "tax" in acct_name.lower():
            tax_total += spl_amount
            continue

        item_id = None
        item_name = spl.get("INVITEM", "").strip()
        if item_name:
            item = db.query(Item).filter(Item.name == item_name).first()
            if item:
                item_id = item.id

        qty_raw = abs(_parse_decimal(spl.get("QNTY", ""))) or Decimal("1")
        qty = _four_places(qty_raw, warnings, doc_num)
        rate = abs(_parse_decimal(spl.get("PRICE", "")))
        if (rate == 0 or qty != qty_raw) and qty > 0:
            # no price in the file, or the quantity was rounded: the price
            # follows the file's amount, so quantity × price is the amount
            # an edit would work out (2.23.0 gate, NEW-95)
            rate = _unit_price(spl_amount, qty)

        line = EstimateLine(
            estimate_id=estimate.id,
            item_id=item_id,
            description=memo or None,
            quantity=qty,
            rate=rate,
            amount=spl_amount,
            line_order=line_order,
        )
        db.add(line)
        subtotal += spl_amount
        line_order += 1

    estimate.subtotal = subtotal
    estimate.tax_amount = tax_total
    estimate.total = subtotal + tax_total
    db.flush()
    return estimate


# A Canadian postal code (A1A 1A1) and the provinces' and territories'
# codes; a US ZIP (12345 or 12345-6789).
_CA_POSTAL = re.compile(r"^[A-Za-z]\d[A-Za-z]\s?\d[A-Za-z]\d$")
_US_ZIP = re.compile(r"^\d{5}(-\d{4})?$")
_PROVINCES = {
    "alberta": "AB",
    "british columbia": "BC",
    "manitoba": "MB",
    "new brunswick": "NB",
    "newfoundland and labrador": "NL",
    "newfoundland": "NL",
    "nova scotia": "NS",
    "northwest territories": "NT",
    "nunavut": "NU",
    "ontario": "ON",
    "prince edward island": "PE",
    "quebec": "QC",
    "québec": "QC",
    "saskatchewan": "SK",
    "yukon": "YT",
}
_STATES = {
    "alabama": "AL",
    "alaska": "AK",
    "arizona": "AZ",
    "arkansas": "AR",
    "california": "CA",
    "colorado": "CO",
    "connecticut": "CT",
    "delaware": "DE",
    "district of columbia": "DC",
    "florida": "FL",
    "georgia": "GA",
    "hawaii": "HI",
    "idaho": "ID",
    "illinois": "IL",
    "indiana": "IN",
    "iowa": "IA",
    "kansas": "KS",
    "kentucky": "KY",
    "louisiana": "LA",
    "maine": "ME",
    "maryland": "MD",
    "massachusetts": "MA",
    "michigan": "MI",
    "minnesota": "MN",
    "mississippi": "MS",
    "missouri": "MO",
    "montana": "MT",
    "nebraska": "NE",
    "nevada": "NV",
    "new hampshire": "NH",
    "new jersey": "NJ",
    "new mexico": "NM",
    "new york": "NY",
    "north carolina": "NC",
    "north dakota": "ND",
    "ohio": "OH",
    "oklahoma": "OK",
    "oregon": "OR",
    "pennsylvania": "PA",
    "rhode island": "RI",
    "south carolina": "SC",
    "south dakota": "SD",
    "tennessee": "TN",
    "texas": "TX",
    "utah": "UT",
    "vermont": "VT",
    "virginia": "VA",
    "washington": "WA",
    "west virginia": "WV",
    "wisconsin": "WI",
    "wyoming": "WY",
    # the territories, which take a US ZIP code
    "puerto rico": "PR",
    "guam": "GU",
    "virgin islands": "VI",
    "american samoa": "AS",
    "northern mariana islands": "MP",
}
_CA_PROVINCES = set(_PROVINCES.values())
# the states and territories, the freely associated states and the
# military's APO/FPO codes (Armed Forces Americas, Europe, Pacific)
_US_STATES = set(_STATES.values()) | {"FM", "MH", "PW", "AA", "AE", "AP"}
_REGION_NAMES = sorted({**_PROVINCES, **_STATES}, key=len, reverse=True)
_POSTAL_END = re.compile(
    r"^(?P<rest>.*?)[,\s]+"
    r"(?P<zip>[A-Za-z]\d[A-Za-z]\s?\d[A-Za-z]\d|\d{5}(?:[-\s]\d{4})?)$"
)
_COUNTRY_LINE = {
    "canada": "CA",
    "ca": "CA",
    "usa": "US",
    "us": "US",
    "u.s.a": "US",
    "u.s": "US",
    "united states": "US",
    "united states of america": "US",
}
# other countries QuickBooks addresses name in a free line ("Wildey, St
# Michael, Barbados"), and their postal codes on a line of their own
_OTHER_COUNTRIES = {
    "barbados": "BB",
    "bahamas": "BS",
    "bermuda": "BM",
    "cayman islands": "KY",
    "jamaica": "JM",
    "mexico": "MX",
    "united kingdom": "GB",
    "england": "GB",
    "france": "FR",
    "germany": "DE",
}
_POSTAL_ONLY = re.compile(r"^[A-Za-z0-9]{2,4}[ -]?[A-Za-z0-9]{2,6}$")


def _city_line(line: str):
    """(city, province or state code, postal code) from "Ottawa, ON  K1A
    0B1", "Tampa FL 33602", "Albany, New York, 12207", "Richmond Hill
    Ontario L4S2A3" or "Buffalo, New York 14202"; None if it isn't one.
    Runs of spaces are one space, and a ZIP keeps its digits however its
    hyphen is spaced ("62704 - 1234", a dangling "62704-")."""
    line = re.sub(r"\s+", " ", line.strip())
    line = re.sub(r"(\d{5})\s*-\s*(\d{4})$", r"\1-\2", line)
    line = re.sub(r"(\d{5})\s*-$", r"\1", line)
    m = _POSTAL_END.match(line)
    if not m:
        return None
    rest = m.group("rest").strip().rstrip(",").strip()
    zipcode = m.group("zip").upper()
    if _CA_POSTAL.match(zipcode):
        zipcode = zipcode.replace(" ", "")
        zipcode = f"{zipcode[:3]} {zipcode[3:]}"
    else:
        zipcode = zipcode.replace(" ", "-")  # "62704 1234" is 62704-1234
    low = rest.lower()
    for name in _REGION_NAMES:
        if low.endswith(name) and (
            len(low) == len(name) or low[-len(name) - 1] in ", "
        ):
            code = _PROVINCES.get(name) or _STATES[name]
            city = rest[: len(rest) - len(name)].strip().rstrip(",").strip()
            return city or None, code, zipcode
    # "OR 97000" alone is SlowBooks' own line for a state and ZIP, no city
    m2 = re.match(r"^(?:(?P<city>.*?)[,\s]+)?(?P<st>[A-Za-z]{2})\.?$", rest)
    if m2 and m2.group("st").upper() in (_CA_PROVINCES | _US_STATES):
        city = (m2.group("city") or "").strip().rstrip(",").strip()
        return city or None, m2.group("st").upper(), zipcode
    # "Astoria, 97103" is SlowBooks' own line for a city and ZIP, no state
    if (
        "," in line[len(m.group("rest")) :]
        and "," not in rest
        and re.search(r"[A-Za-z]", rest)
        and not re.search(r"\d", rest)
    ):
        return rest, None, zipcode
    return None


_COUNTRY_END = re.compile(
    r"^(?P<rest>.*?)[,\s]+(?P<country>"
    + "|".join(
        re.escape(n).replace(r"\.", r"\.?")
        for n in sorted({**_COUNTRY_LINE, **_OTHER_COUNTRIES}, key=len, reverse=True)
    )
    + r")\.?$",
    re.IGNORECASE,
)


def _city_line_country(line: str):
    """(city, state, ZIP, country code or None) from a city line, which may
    end in its country ("Springfield, IL 62704 USA", "Toronto, ON M5E 1E5,
    Canada"); None if it isn't one. The country is taken off only when what
    is left is a city line, so "Sacramento, CA" stays a city and state."""
    found = _city_line(line)
    if found:
        return (*found, None)
    m = _COUNTRY_END.match(line.strip())
    if m:
        found = _city_line(m.group("rest"))
        if found:
            key = m.group("country").lower().strip(".")
            return (*found, _COUNTRY_LINE.get(key) or _OTHER_COUNTRIES.get(key))
    return None


def _foreign_line(line: str):
    """(city, region, country code) from "Wildey, St Michael, Barbados";
    None if the line names no country kept above. The country must follow a
    comma ("88 Jamaica" is a street, "Santa Fe, New Mexico" a state), and
    something other than a number must come before it."""
    for name, code in _OTHER_COUNTRIES.items():
        m = re.search(rf",\s*{re.escape(name)}\.?$", line, re.IGNORECASE)
        if m:
            parts = [p.strip() for p in line[: m.start()].split(",") if p.strip()]
            if not any(re.search(r"[^\d\s]", p) for p in parts):
                return None
            city = parts[0]
            region = ", ".join(parts[1:]) or None
            return city, region, code
    return None


def _city_line_no_zip(line: str):
    """(city, state or province code, None) from "Astoria, OR" or "Santa
    Fe, New Mexico": a city line with no ZIP, as SlowBooks' own export
    writes one for a contact with no ZIP; None if it isn't one."""
    m = re.match(r"^(?P<city>[^,]+),\s*(?P<st>[^,]+?)\.?$", line.strip())
    if not m or not re.search(r"[A-Za-z]", m.group("city")):
        return None
    st = m.group("st").strip()
    code = _PROVINCES.get(st.lower()) or _STATES.get(st.lower())
    if not code and st.upper() in (_CA_PROVINCES | _US_STATES):
        code = st.upper()
    if not code:
        return None
    return m.group("city").strip(), code, None


# a "City, ST ZIP" line _city_line does not take, as the import always split
# ADDR4: a ZIP that lost its leading zero ("Boston, MA 2108"), nine digits
# with no hyphen, "D.C.", an old abbreviation ("Ill.") or another spelling
_LOOSE_CITY_LINE = re.compile(
    r"^(?P<city>[^,\d]*[A-Za-z][^,\d]*),\s*"
    r"(?P<st>[A-Za-z][A-Za-z.]*)"
    r"(?:\s+(?P<zip>\d{4,9}|\d{5}-\d{4}))?$"
)
# a city and ZIP with no comma: "Springfield 62704", a ZIP+4, a ZIP that lost
# its leading zero or its hyphen ("Boston 2108"), a Canadian postal code
_CITY_ZIP_LINE = re.compile(
    r"^(?P<city>[A-Za-z][A-Za-z .'-]*?)\s+"
    r"(?P<zip>\d{5}\s*-\s*\d{4}|\d{5}\s\d{4}|\d{4,9}|[A-Za-z]\d[A-Za-z]\s?\d[A-Za-z]\d)$"
)
# a unit after a comma is still the street ("Main Plaza, Suite 1200")
_UNIT_WORD = re.compile(
    r"^(?:suite|ste|unit|apt|apartment|room|rm|floor|fl|bldg|building|box|"
    r"dept|po|p\.o)\.?$",
    re.IGNORECASE,
)
# a box, route or road number is not a city and its ZIP ("Lockbox 60690")
_NOT_A_CITY = re.compile(
    r"^(?:lock\s*box|pmb|drawer|highway|hwy|route|rte|rr|county\s+road)\b",
    re.IGNORECASE,
)
# a first line that is a unit or route number ("Suite 200", "RR 2"): part of
# the street, never someone to attend
_UNIT_LINE = re.compile(
    r"^(?:suite|ste|unit|apt|apartment|room|rm|floor|fl|bldg|building|dept|"
    r"rr|route|rte|lock\s*box|pmb|drawer)\.?\s*#?\s*[A-Za-z]?\d",
    re.IGNORECASE,
)
# a phone number on a line of its own
_PHONE_LINE = re.compile(r"^(?:ph(?:one)?|tel|fax)?[.:\s]*[\d()+.\-\s/x]{7,}$", re.I)


def _city_zip_line(line: str):
    """(city, None, ZIP, country code or None) from a city and ZIP with no
    comma ("Springfield 62704", "Springfield 62704-1234 USA", "Toronto
    M5E1E5"); None if it isn't one, or if it is a box or route number
    ("Box 62704", "Lockbox 60690")."""
    line = re.sub(r"\s+", " ", line.strip())
    country = None
    m = _CITY_ZIP_LINE.match(line)
    if not m:
        c = _COUNTRY_END.match(line)
        m = _CITY_ZIP_LINE.match(c.group("rest").strip()) if c else None
        if m:
            key = c.group("country").lower().strip(".")
            country = _COUNTRY_LINE.get(key) or _OTHER_COUNTRIES.get(key)
    if not m:
        return None
    city = m.group("city").strip()
    if _UNIT_WORD.match(city.split()[0]) or _NOT_A_CITY.match(city):
        return None
    zipcode = m.group("zip").upper()
    if _CA_POSTAL.match(zipcode):
        zipcode = zipcode.replace(" ", "")
        zipcode = f"{zipcode[:3]} {zipcode[3:]}"
        country = country or "CA"
    else:
        zipcode = re.sub(r"^(\d{5})\s*[-\s]\s*(\d{4})$", r"\1-\2", zipcode)
    return city, None, zipcode, country


def _loose_city_line(line: str):
    """(city, state, ZIP, country code or None) from a "City, ST ZIP" line
    the readers above pass over, read as the import always read ADDR4, or a
    city and ZIP with no comma (_city_zip_line); None if it isn't one. The
    state is kept as written, unless it is a known code with dots
    ("D.C." is DC)."""
    found = _city_zip_line(line)
    if found:
        return found
    m = _LOOSE_CITY_LINE.match(line.strip())
    if not m or _STREET_START.match(line) or _UNIT_WORD.match(m.group("st")):
        return None
    st = m.group("st")
    letters = len(re.sub(r"[^A-Za-z]", "", st))
    if not 2 <= letters <= 14:
        return None
    if not m.group("zip") and ("." not in st or letters > 6):
        return None  # a city and an abbreviation with no ZIP: "Washington, D.C."
    if st.replace(".", "").upper() in (_CA_PROVINCES | _US_STATES):
        st = st.replace(".", "").upper()
    return m.group("city").strip(), st, m.group("zip"), None


def _note_line(line: str) -> bool:
    """Whether a line is a note after the city line: someone to attend or a
    phone number."""
    return bool(_ATTN_WORD.match(line) or _PHONE_LINE.match(line))


# a separator or word that brings in someone to attend after the name
# ("Stone Law Firm - Jordan Reyes", "Quill Legal Attn Sam Patel")
_ATTN_SEP = re.compile(r"^(?:\s*[-–—]\s|\s+[-–—]|\s*:)")
_ATTN_WORD = re.compile(r"^(?:attn|attention|c/o)\b[.:]?", re.IGNORECASE)
# a line that starts like a street: "1200 Lakeshore Road", "P.O. Box 20"
_STREET_START = re.compile(
    r"^(?:\d+(?:-\d+)?\s+\S|p\.?\s*o\.?\s*box\b|box\s+\d)", re.IGNORECASE
)


def _clean(value) -> str:
    return (value or "").strip().strip('"').strip()


def _row_names(row: dict) -> set:
    """The ways a list row's first address line can name who it goes to:
    the list name, the company, the print-as name, a person's first and
    last name ("John Smith" for "Smith, John", with the middle initial or
    the salutation or both), and each part of a sub-customer's
    "Parent:Sub" name: its own name, or its parent's, which QuickBooks
    puts on a sub-customer's first bill-to line. A part that reads as a
    street ("6856 Ocean View", a job named after its address) is left out:
    a line that says it is the street."""
    names = {_clean(row.get(k)).lower() for k in ("NAME", "COMPANYNAME", "PRINTAS")}
    full = _clean(row.get("NAME"))
    if ":" in full:
        names.update(
            part.strip().lower()
            for part in full.split(":")
            if not _STREET_START.match(part.strip())
        )
    first, mid, last, sal = (
        _clean(row.get(k)) for k in ("FIRSTNAME", "MIDINIT", "LASTNAME", "SALUTATION")
    )
    if first and last:
        mids = {"", mid, f"{mid.rstrip('.')}." if mid else ""}
        for s in ("", sal):
            for m in mids:
                names.add(" ".join(p for p in (s, first, m, last) if p).lower())
    return names - {""}


def _name_line(line: str, names: set):
    """None if ``line`` isn't the contact's name; otherwise what the line
    adds to it ("" if nothing). QuickBooks' first address line is who it
    goes to: the name ("Acme Supply Inc"), the name in full where the
    list's name is short ("Smith Plumbing & Heating Inc" for "Smith
    Plumbing"), or the name and someone to attend after a dash, a colon or
    "attn" ("Stone Law Firm - Jordan Reyes", "Birch Law - attn Kim Wu").
    A name never ends inside a word: "Ace" is not "Acetylene Supply Co"."""
    low = line.lower()
    for name in sorted(names, key=len, reverse=True):
        if not low.startswith(name):
            continue
        rest = line[len(name) :]
        if rest[:1].isalnum() and name[-1:].isalnum():
            continue
        sep = _ATTN_SEP.match(rest)
        if sep:
            rest = rest[sep.end() :].strip()
        else:
            rest = rest.lstrip(" ,.;")
            if not _ATTN_WORD.match(rest):
                return ""
        rest = _ATTN_WORD.sub("", rest, count=1)
        return rest.strip(" .,:;-–—").strip()
    return None


def _spelling(name: str) -> str:
    """A name with its case, punctuation and a leading "The" set aside:
    "The Acme Supply, Inc." and "acme supply inc" are one name."""
    words = re.sub(r"[^\w\s]", "", name.lower()).split()
    if words[:1] == ["the"]:
        words = words[1:]
    return " ".join(words)


# endings a company name is written with or without
_COMPANY_ENDINGS = {
    "inc",
    "incorporated",
    "co",
    "company",
    "corp",
    "corporation",
    "llc",
    "ltd",
    "limited",
}


def _company_words(name: str) -> list:
    """A company name's words with its spelling (_spelling), "and" or "&",
    and an ending such as Inc, Co or Corporation set aside."""
    words = [w for w in _spelling(name).split() if w != "and"]
    while words and words[-1] in _COMPANY_ENDINGS:
        words.pop()
    return words


def _same_company(line: str, names: set, first_word: bool = False) -> bool:
    """Whether a line is one of ``names`` written another way: "Acme Supply
    Co." for "Acme Supply Company", "Smith and Sons" for "Smith & Sons", or,
    with ``first_word``, its first word alone ("ACME" for "Acme Supply")."""
    words = _company_words(line)
    if not words:
        return False
    for name in names:
        full = _company_words(name)
        if full and words == full:
            return True
        if first_word and full and len(words) == 1 and full[0] == words[0]:
            return True
    return False


def _address_like(line: str) -> bool:
    """Whether a line reads as part of an address: a street, a P.O. box, a
    city line, or a country."""
    key = line.lower().strip(".").strip()
    return bool(
        key in _COUNTRY_LINE
        or key in _OTHER_COUNTRIES
        or _STREET_START.match(line)
        or _city_line(line)
        or _foreign_line(line)
    )


def _owner_line(row: dict, prefix: str = "ADDR"):
    """(the first address line, the row without it) when that line is who
    the address goes to; (None, row) when it is part of the address. This
    is the rule the import always had for a file that carries no company
    column (SlowBooks' own vendor export, an older or hand-made file): the
    first line is the company, unless it reads as a street, a city line or
    a country. A line that starts with a number is the street only when the
    city line is the very next line, as on a vendor entered street-first
    ("1200 Lakeshore Road", then "Springfield, IL 62704"); a company whose
    name starts with a number ("24 Hour Fitness") keeps it otherwise. Only
    the first line can be the owner line: when it is blank, the address
    starts on the next line, as the import always read it."""
    key = f"{prefix}1"
    line = _clean(row.get(key))
    if not line:
        return None, row
    later = [_clean(row.get(f"{prefix}{i}")) for i in range(2, 6)]
    if (
        _city_line(line)
        and not _STREET_START.match(line)
        and any(_city_line(ln) for ln in later if ln)
    ):
        # a city line further down: this one is a name that ends in a state
        # and ZIP ("Ohio Valley Electric, OH 45601")
        return line, {**row, key: ""}
    if _name_line(line, _row_names(row)) is None and _address_like(line):
        nxt = _clean(row.get(f"{prefix}2"))
        city_next = bool(nxt) and not _STREET_START.match(nxt)
        city_next = city_next and bool(_address_like(nxt) or _city_line_no_zip(nxt))
        if not _STREET_START.match(line) or city_next:
            return None, row
    return line, {**row, key: ""}


def _address(row: dict, prefix: str = "ADDR", name_first: bool = True) -> dict:
    """A list row's address as SlowBooks keeps it.

    QuickBooks keeps up to five free lines (ADDR1-5 on a vendor, BADDR1-5
    and SADDR1-5 on a customer), and how they are used varies: "Name /
    street / City, Prov  Postal" on one, "street / City, Province, Postal /
    Attn: …" on the next. A first line that is the name or company name is
    left off; with the company column filled, so is a first line that isn't
    part of the address when a street follows it (a contact goes to Attn);
    a line that is a country gives the country; the line that
    reads as a city, province and postal code (or city, state and ZIP, with
    or without its country after it, or a city and another country, its
    postal code on the next line) gives those, line 4 first, with or
    without its ZIP ("City, ST" there beats a note below it); failing that,
    a last line "City, ST" with no ZIP, or line 4 as "City, ST" or a city
    alone, whatever follows it, is the city line, as the import always read
    line 4;
    every other line is the street, in order (a second and later line join
    Address 2). ``name_first`` False: the caller has already taken the
    first line as who the address goes to (_owner_line), so no second line
    is left off as the name."""
    lines = [_clean(row.get(f"{prefix}{i}")) for i in range(1, 6)]
    lines = [ln for ln in lines if ln]
    line4 = _clean(row.get(f"{prefix}4"))
    attn = None
    if lines and name_first:
        names = _row_names(row)
        attn = _name_line(lines[0], names)
        if attn is not None:
            lines = lines[1:]
        elif (
            _clean(row.get("COMPANYNAME"))
            and lines[0] == _clean(row.get(f"{prefix}1"))
            and not _address_like(lines[0])
            and (
                any(_STREET_START.match(ln) for ln in lines[1:])
                or (len(lines) > 1 and _same_company(lines[1], names))
            )
        ):
            # the company column is filled: a first line that isn't part of
            # the address is who it goes to, as the import always read it,
            # spelled another way ("Acme Supply, Inc.") or a contact, with
            # the street (or the company again) below it; a contact is kept
            # as Attn
            first, lines = lines[0], lines[1:]
            attn = "" if _same_company(first, names, first_word=True) else first
            if lines and _same_company(lines[0], names):
                lines = lines[1:]  # the company again, under a contact
    country = None
    kept = []
    for ln in lines:
        key = ln.lower().strip(".").strip()
        if key in _COUNTRY_LINE:
            country = _COUNTRY_LINE[key]
        elif key in _OTHER_COUNTRIES:
            country = _OTHER_COUNTRIES[key]
        else:
            kept.append(ln)
    lines = kept
    city = state = zipcode = None
    # line 4 first, as the import always read it, with or without its ZIP
    # ("Springfield, IL"), then from the bottom up: a note under the city
    # line ("Store ID 55012", "Lockbox, 60690") is not the city
    found = None
    if line4 in lines:
        at = lines.index(line4)
        found = _city_line_country(line4)
        if not found:
            no_zip = _city_line_no_zip(line4)
            found = (*no_zip, None) if no_zip else None
    if not found:
        for i in range(len(lines) - 1, -1, -1):
            found = _city_line_country(lines[i])
            if found:
                at = i
                break
    if found:
        city, state, zipcode, named = found
        country = country or named
        lines = lines[:at] + lines[at + 1 :]
        if country is None:
            canada = state in _CA_PROVINCES or (zipcode and _CA_POSTAL.match(zipcode))
            country = "CA" if canada else "US"
    else:
        for i in range(len(lines) - 1, -1, -1):
            found = _foreign_line(lines[i])
            if found:
                city, state, country = found
                nxt = lines[i + 1] if i + 1 < len(lines) else ""
                if nxt and _POSTAL_ONLY.match(nxt) and any(c.isdigit() for c in nxt):
                    zipcode = nxt.upper()
                    lines = lines[:i] + lines[i + 2 :]
                else:
                    lines = lines[:i] + lines[i + 1 :]
                break
        else:
            # the last line, or line 4 when only a note (Attn, a phone
            # number) follows it
            at = len(lines) - 1
            if line4 in lines:
                i4 = lines.index(line4)
                if all(_note_line(ln) for ln in lines[i4 + 1 :]):
                    at = i4
            last = lines[at] if lines else ""
            found = _city_line_no_zip(last) if last else None
            loose = None
            if not found and line4 in lines:
                # failing all of those, ADDR4 as the import always split it,
                # whatever follows it
                found = _city_line_no_zip(line4)
                if found:
                    at = lines.index(line4)
                else:
                    loose = _loose_city_line(line4)
            if found:
                city, state, _ = found
                lines = lines[:at] + lines[at + 1 :]
                if country is None:
                    country = "CA" if state in _CA_PROVINCES else "US"
            elif loose:
                city, state, zipcode, named = loose
                country = country or named
                lines.remove(line4)
            elif (
                line4 in lines
                and not re.search(r"[\d,]", line4)
                and not _ATTN_WORD.match(line4)
            ):
                city = line4
                lines.remove(line4)
    if attn and _UNIT_LINE.match(attn):
        lines.append(attn)  # "Suite 200" above the street is the street
    elif attn:
        attn = _ATTN_WORD.sub("", attn, count=1).strip(" .,:;-–—").strip()
        if attn:
            lines.append(f"Attn: {attn}")
    return {
        "street1": lines[0] if lines else None,
        "street2": ", ".join(lines[1:]) or None,
        "city": city,
        "state": state,
        "zip": zipcode,
        "country": country,
    }


# ============================================================================
# Validation (pre-flight check without importing)
# ============================================================================


def validate_iif(content: str) -> dict:
    """Validate an IIF file and return a report without modifying the database.

    Checks:
    - File structure (has valid headers)
    - Account types are recognized
    - Transaction blocks are balanced (TRNS amount = -sum(SPL amounts))
    - Required fields present (NAME for lists, TRNSTYPE/DATE for transactions)
    """
    report = {
        "valid": True,
        "sections_found": [],
        "record_counts": {},
        "warnings": [],
        "errors": [],
        "caps_names": 0,
        "caps_name_examples": [],
        "unsupported": [],
        "unsupported_counts": {},
        "customer_job_names": 0,
        "nested_customer_job_names": [],
    }

    try:
        parsed = parse_iif(content)
    except Exception:
        # No exception text in the client-facing report (it can leak
        # internals — py/stack-trace-exposure); details go to the log.
        logger.exception("Failed to parse IIF file during validation")
        report["valid"] = False
        report["errors"].append(
            "Failed to parse IIF file — it does not look like valid IIF."
        )
        return report

    # Check what sections exist
    for section in ["ACCNT", "CLASS", "CUST", "VEND", "INVITEM"]:
        count = len(parsed.get(section, []))
        if count > 0:
            report["sections_found"].append(section)
            report["record_counts"][section] = count

    txn_count = len(parsed.get("TRNS", []))
    if txn_count > 0:
        report["sections_found"].append("TRNS")
        report["record_counts"]["TRNS"] = txn_count

    if not report["sections_found"]:
        report["valid"] = False
        report["errors"].append("No valid IIF sections found in file")
        return report

    # Validate accounts
    for i, row in enumerate(parsed.get("ACCNT", [])):
        name = row.get("NAME", "").strip()
        if not name:
            report["errors"].append(f"Account row {i + 1}: missing NAME")
            report["valid"] = False
        atype = row.get("ACCNTTYPE", "").strip().upper()
        if atype in IIF_SKIPPED_TYPES:
            report["warnings"].append(
                f"Account '{name}': non-posting (estimates, purchase orders), "
                f"will be skipped"
            )
        elif atype and atype not in IIF_TO_ACCOUNT_TYPE:
            report["warnings"].append(
                f"Account '{name}': unrecognized type '{atype}' (will default to Expense)"
            )

    # Validate classes
    for i, row in enumerate(parsed.get("CLASS", [])):
        name = row.get("NAME", "").strip()
        if not name:
            report["errors"].append(f"Class row {i + 1}: missing NAME")
            report["valid"] = False
        elif len(name) > _CLASS_NAME_MAX:
            report["errors"].append(
                f"Class row {i + 1}: name is {len(name)} characters, over the "
                f"{_CLASS_NAME_MAX}-character limit"
            )
            report["valid"] = False

    # Validate customers
    for i, row in enumerate(parsed.get("CUST", [])):
        if not row.get("NAME", "").strip():
            report["errors"].append(f"Customer row {i + 1}: missing NAME")
            report["valid"] = False
        elif split_customer_job(row["NAME"])[1]:
            # "Customer:Job" rows: jobs, or sub-customers if the person
            # importing says so (#638)
            report["customer_job_names"] += 1
            name = row["NAME"].strip()
            if nested_customer_job(name):
                # "A:B:C": one level is kept, and the person is told
                # before importing (#638 review)
                parent_name, child = split_customer_job(name)
                report["nested_customer_job_names"].append(name)
                report["warnings"].append(
                    f"Customer '{name}' has more than one level (a sub-job, "
                    f"or a sub-customer under a sub-customer); it will be "
                    f"imported as '{parent_name}' with job or sub-customer "
                    f"'{child}' (one level deep)"
                )

    # Validate vendors
    for i, row in enumerate(parsed.get("VEND", [])):
        if not row.get("NAME", "").strip():
            report["errors"].append(f"Vendor row {i + 1}: missing NAME")
            report["valid"] = False

    # A value longer than its column is cut to fit on import, and said so:
    # the same sentences before the person decides (column_fit)
    for section, model, fields in (
        ("CUST", Customer, _customer_fields),
        ("VEND", Vendor, _vendor_fields),
    ):
        for row in parsed.get(section, []):
            name = row.get("NAME", "").strip()[:200]
            if not name or (section == "CUST" and split_customer_job(name)[1]):
                # a "Customer:Job" row is a job, or a sub-customer under its
                # own name, as the person importing chooses: said on import
                continue
            try:
                record = model(name=name, **fields(row))
            except Exception:
                continue  # the import names the row it cannot read
            for sentence in fit_notes(record):
                if sentence not in report["warnings"]:
                    report["warnings"].append(sentence)

    # Validate items
    for i, row in enumerate(parsed.get("INVITEM", [])):
        name = row.get("NAME", "").strip()
        if not name:
            report["errors"].append(f"Item row {i + 1}: missing NAME")
            report["valid"] = False
        itype = row.get("INVITEMTYPE", "").strip().upper()
        if itype and itype not in IIF_TO_ITEM_TYPE:
            report["warnings"].append(
                f"Item '{name}': unrecognized type '{itype}' (will default to Service)"
            )

    # Validate transaction blocks
    unsupported = []
    for i, block in enumerate(parsed.get("TRNS", [])):
        trns = block.get("trns", {})
        trns_type = trns.get("TRNSTYPE", "").strip()
        if not trns_type:
            report["errors"].append(f"Transaction block {i + 1}: missing TRNSTYPE")
            report["valid"] = False
            continue
        if trns_type.upper() not in SUPPORTED_TRNS_TYPES:
            unsupported.append(_block_identity(i, trns))

        trns_date = trns.get("DATE", "").strip()
        if not trns_date:
            report["warnings"].append(
                f"Transaction block {i + 1} ({trns_type}): missing DATE"
            )

        # Check balance: TRNS amount should equal -sum(SPL amounts)
        trns_amt = _parse_decimal(trns.get("AMOUNT", ""))
        spl_total = sum(
            _parse_decimal(s.get("AMOUNT", "")) for s in block.get("spl", [])
        )
        balance = trns_amt + spl_total
        if abs(balance) > Decimal("0.01"):
            report["warnings"].append(
                f"Transaction block {i + 1} ({trns_type}): unbalanced by {balance} "
                f"(TRNS={trns_amt}, SPL total={spl_total})"
            )

    # The blocks the import would not take, named before the person decides
    # (#288): the file stays valid, the warning says what and where.
    report["unsupported"] = unsupported
    counts_by_type: dict = {}
    for u in unsupported:
        counts_by_type[u["type"]] = counts_by_type.get(u["type"], 0) + 1
    report["unsupported_counts"] = counts_by_type
    report["warnings"].extend(_unsupported_warnings(unsupported))

    # What "Change ALL-CAPS names" would do to this file, shown before the
    # person decides; the file itself is left as it is.
    changes = retitle_all_caps(parsed)
    report["caps_names"] = len(changes)
    report["caps_name_examples"] = [
        {"name": old, "becomes": new} for old, new in changes[:6]
    ]
    return report


# ============================================================================
# Master import orchestrator
# ============================================================================


def import_all(
    db: Session,
    content: str,
    retitle_names: bool = False,
    adjusting: bool = False,
    posted_by: str = None,
    sub_customers: bool = False,
) -> dict:
    """Import an entire IIF file (see _import_all). A value longer than its
    column is cut to the column's length and the answer says so
    (column_fit): PostgreSQL refuses the row otherwise."""
    cut: list[str] = []
    with fit_to_columns(db, cut):
        result = _import_all(
            db,
            content,
            retitle_names=retitle_names,
            adjusting=adjusting,
            posted_by=posted_by,
            sub_customers=sub_customers,
        )
    return add_notes(result, cut)


def _import_all(
    db: Session,
    content: str,
    retitle_names: bool = False,
    adjusting: bool = False,
    posted_by: str = None,
    sub_customers: bool = False,
) -> dict:
    """Import an entire IIF file into SlowBooks.

    Processes in dependency order: classes -> accounts -> customers ->
    vendors -> items -> transactions.
    Returns counts of imported records and any errors.

    ``retitle_names``: the person importing asked for ALL-CAPS customer,
    vendor and account names in normal capitalization (retitle_all_caps).
    ``sub_customers``: the file's "Customer:Job" names are sub-customers,
    not jobs (#638; see import_customers).
    """
    result = {
        "classes": 0,
        "accounts": 0,
        "opening_balance_lines": 0,
        "customers": 0,
        "vendors": 0,
        "items": 0,
        "invoices": 0,
        "payments": 0,
        "sales_receipts": 0,
        "estimates": 0,
        "bills": 0,
        "deposits": 0,
        "ledger_entries": 0,
        "journal_entries": 0,
        "names_changed": 0,
        "errors": [],
        "warnings": [],
        "transaction_blocks": 0,
        "unsupported": 0,
        "unsupported_blocks": [],
    }

    parsed = parse_iif(content)
    if retitle_names:
        result["names_changed"] = len(retitle_all_caps(parsed))

    # Import lists first (order matters for FK resolution)

    # Classes have no dependencies of their own, but transactions cite them
    # by name, and a class the list did not carry is created on first sight (#308) — so the list
    # lands before anything that can carry a CLASS.
    if parsed["CLASS"]:
        r = import_classes(db, parsed["CLASS"])
        result["classes"] = r["imported"]
        result["errors"].extend(r["errors"])

    if parsed["ACCNT"]:
        r = import_accounts(db, parsed["ACCNT"])
        result["accounts"] = r["imported"]
        result["errors"].extend(r["errors"])
        result["warnings"].extend(r.get("warnings", []))
        ob = r.get("opening_balance") or {}
        if ob.get("created"):
            result["opening_balance_lines"] = ob.get("line_count", 0)

    if parsed["CUST"]:
        r = import_customers(db, parsed["CUST"], sub_customers=sub_customers)
        result["customers"] = r["imported"]
        result["errors"].extend(r["errors"])
        result["warnings"].extend(r.get("warnings", []))

    if parsed["VEND"]:
        r = import_vendors(db, parsed["VEND"])
        result["vendors"] = r["imported"]
        result["errors"].extend(r["errors"])

    if parsed["INVITEM"]:
        r = import_items(db, parsed["INVITEM"])
        result["items"] = r["imported"]
        result["errors"].extend(r["errors"])

    # Import transactions
    if parsed["TRNS"]:
        r = import_transactions(
            db, parsed["TRNS"], adjusting, posted_by, sub_customers=sub_customers
        )
        counts = r["imported"]
        result["invoices"] = counts.get("invoices", 0)
        result["payments"] = counts.get("payments", 0)
        result["sales_receipts"] = counts.get("sales_receipts", 0)
        result["estimates"] = counts.get("estimates", 0)
        result["bills"] = counts.get("bills", 0)
        result["deposits"] = counts.get("deposits", 0)
        result["ledger_entries"] = counts.get("ledger_entries", 0)
        result["journal_entries"] = counts.get("journal_entries", 0)
        result["duplicates_skipped"] = counts.get("duplicates_skipped", 0)
        # every parsed block accounted for: imported + duplicates +
        # unsupported + failed = transaction_blocks (#288)
        result["transaction_blocks"] = len(parsed["TRNS"])
        result["unsupported"] = counts.get("unsupported", 0)
        result["unsupported_blocks"] = r.get("unsupported", [])
        result["errors"].extend(r["errors"])
        # said once: a three-level name the customer list already
        # warned about is not repeated for each transaction naming it
        result["warnings"].extend(
            w for w in r.get("warnings", []) if w not in result["warnings"]
        )

    db.commit()
    # the payments it created get their cash-basis lines now (#483)
    from app.services.cash_basis import backfill_after_import

    backfill_after_import(db)
    return result
