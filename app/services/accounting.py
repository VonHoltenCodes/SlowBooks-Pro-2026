# ============================================================================
# The heart of the double-entry system. Every financial event (invoice,
# payment, bank transaction) creates a balanced journal entry through this
# service — sum(debits) == sum(credits), exact Decimal math.
# ============================================================================

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException
from sqlalchemy import func, update
from sqlalchemy.orm import Session
from sqlalchemy.orm.util import identity_key

from app.models.transactions import (
    BASES,
    BASIS_ACCRUAL,
    BASIS_CASH,
    LEDGER_BASIS_OPTION,
    READ_ALL,
    Transaction,
    TransactionLine,
)
from app.models.accounts import Account, AccountType
from app.services import control_accounts
from app.services.safe_errors import DataProblem

CENT = Decimal("0.01")


def quantize_to(value, exp: Decimal, rounding=ROUND_HALF_UP) -> Decimal:
    """Coerce to Decimal quantized to an arbitrary exponent (half-up).

    For non-money precisions (4-decimal unit costs, quantities). None/falsy
    coerce to 0 so callers can quantize optional/nullable amounts directly.
    """
    if not isinstance(value, Decimal):
        value = Decimal(str(value or 0))
    return value.quantize(exp, rounding=rounding)


def _q(value) -> Decimal:
    """Coerce to Decimal rounded to two places (half-up, matches PostgreSQL default).

    This is the single canonical money-quantize helper for the app. None/falsy
    coerce to 0.00 so callers can quantize optional/nullable amounts directly.
    """
    return quantize_to(value, CENT)


# Public alias — reads more clearly at call sites that prefer a descriptive name.
quantize_cents = _q


# Money columns are Numeric(15, 2); app.schemas.common.MAX_LINE_AMOUNT is the
# same figure for a single line.
MAX_DOCUMENT_AMOUNT = Decimal("9999999999999.99")


def refuse_total_past_column(*figures) -> None:
    """422 when a document's subtotal, tax or total (after markups and tax)
    would not fit a money column, so it is a sentence, never a 500."""
    if any(abs(Decimal(str(f))) > MAX_DOCUMENT_AMOUNT for f in figures):
        raise HTTPException(
            status_code=422,
            detail=(
                "This document comes to more than a document can be "
                f"({MAX_DOCUMENT_AMOUNT:,.2f}) once markups and tax are added. "
                "Split the work across documents."
            ),
        )


def compute_line_totals(lines, tax_rate) -> tuple[Decimal, Decimal, Decimal]:
    """Return (subtotal, tax_amount, total), each quantized to 2 decimals.

    `lines` is any iterable of objects with .quantity and .rate attributes.
    Rounds each line's amount before summing so per-line DB storage matches the
    sum (prevents drift between stored invoice.total and DB-rounded journal
    lines).
    """
    lines = list(lines)
    subtotal = _q(
        sum(
            (
                _q(Decimal(str(line.quantity)) * Decimal(str(line.rate)))
                for line in lines
            ),
            Decimal("0"),
        )
    )
    tax_amount = _q(taxable_subtotal(lines) * Decimal(str(tax_rate or 0)))
    total = _q(subtotal + tax_amount)
    return subtotal, tax_amount, total


def taxed_copy_lines(lines, customer, exempt=False):
    """Lines a NEW document is built from (an estimate converting, an invoice
    being duplicated, a recurring template running), with each line's tax
    flag as the customer stands TODAY: a customer marked non-taxable pays no
    tax on any line, whatever the source said. Returns lightweight objects
    carrying quantity, rate and is_taxable for compute_line_totals, in the
    source order, plus the flags to store on the new lines.

    Copying the source's tax instead charged a reseller tax on a new invoice
    converted from an estimate saved before the exemption applied (2.16.2
    gate, skytech — booked to Sales Tax Payable). ``exempt`` is the new
    document's "Tax exempt" switch (#864), which unticks every line too."""
    from types import SimpleNamespace

    exempt = exempt or (customer is not None and customer.is_taxable is False)
    out = []
    for ln in lines:
        flag = False if exempt else (getattr(ln, "is_taxable", None) is not False)
        out.append(SimpleNamespace(quantity=ln.quantity, rate=ln.rate, is_taxable=flag))
    return out


def taxable_subtotal(lines) -> Decimal:
    """Sum of the lines the tax rate applies to. A line without an
    is_taxable attribute (or with it None) counts as taxable — the pre-
    per-line behaviour — so every caller that never heard of the flag keeps
    its numbers."""
    return _q(
        sum(
            (
                _q(Decimal(str(line.quantity)) * Decimal(str(line.rate)))
                for line in lines
                if getattr(line, "is_taxable", None) is not False
            ),
            Decimal("0"),
        )
    )


def _cost_type_of(db: Session, cost_code_id) -> str | None:
    """The cost type a coded line belongs to, so job roll-ups by type never
    have to re-join the code table."""
    if not cost_code_id:
        return None
    from app.models.cost_codes import CostCode

    code = db.get(CostCode, cost_code_id)
    return code.cost_type if code else None


# The split memo column's width (String(300)). A reversal prefixes "VOID: "
# to the original memo, so a memo of 295-300 characters came out 301-306 and
# PostgreSQL refused the row at commit: the void answered 500 and the entry
# could never be voided. A void is system-generated, so its memo is cut to fit
# rather than refused; the original line keeps its full text.
LINE_MEMO_MAX = TransactionLine.__table__.c.description.type.length


def fit_line_memo(text: str | None) -> str | None:
    """A memo the app copies onto a split from somewhere wider (a prefix
    plus a document's own text), cut to the column's width. The document
    keeps its full text; only the posted split's copy is shortened."""
    return text[:LINE_MEMO_MAX] if text else text


def void_line_memo(description: str | None) -> str:
    """The memo for a reversing line: "VOID: " + the original, cut to the
    column's width so voiding never fails on the length of a memo."""
    return fit_line_memo(f"VOID: {description or ''}")


def reversing_lines(lines) -> list[dict]:
    """Mirror-image line dicts for a void: debit and credit swapped, the
    description prefixed VOID:, and every dimension (job, class, cost code,
    cost type, equipment, function) carried over so the by-class, by-job and
    functional reports net to zero for the voided document instead of
    leaving the tag on one side. The basis comes over too (#483): a cash
    recognition line is undone by a cash line, an accrual one by an
    accrual one, so each reading nets to zero."""
    return [
        {
            "account_id": ol.account_id,
            "debit": ol.credit,
            "credit": ol.debit,
            "description": void_line_memo(ol.description),
            "job_id": ol.job_id,
            "class_id": ol.class_id,
            "cost_code_id": ol.cost_code_id,
            "cost_type": ol.cost_type,
            "equipment_id": getattr(ol, "equipment_id", None),
            "function": ol.function,
            "basis": getattr(ol, "basis", None),
        }
        for ol in lines
    ]


def all_lines(db: Session, transaction_id: int) -> list[TransactionLine]:
    """Every line posted in an entry, whatever its basis (#483). The session
    reads the accrual lines by default; a void that copies the entry it
    reverses, or a repair, must see a journal entry's cash lines too. The
    cash lines an older version wrote in a payment's entry are not its
    postings: what the payment recognizes is worked out (#1843), and what a
    closed period was filed with, cash_filing reverses."""
    from app.db_definitions import CASH_DERIVED_SOURCES

    lines = (
        db.query(TransactionLine)
        .filter(TransactionLine.transaction_id == transaction_id)
        .order_by(TransactionLine.id)
        .execution_options(**{LEDGER_BASIS_OPTION: READ_ALL})
        .all()
    )
    if lines and lines[0].transaction.source_type in CASH_DERIVED_SOURCES:
        return [ln for ln in lines if ln.basis != BASIS_CASH]
    return lines


def apply_balance_deltas(db: Session, deltas: dict) -> None:
    """Apply per-account balance changes with an atomic SQL update.

    `deltas` maps account_id -> signed Decimal already in the account's
    natural direction (debit-normal accounts get debit-credit, the rest
    credit-debit). A single `UPDATE accounts SET balance = balance + delta`
    per account is what keeps the stored balance correct under concurrency:
    the old read-modify-write in Python (`account.balance += delta`) lets two
    sessions posting to the same account on Postgres both read the same
    starting balance and one overwrite the other, silently dropping an update
    — the journal lines stayed right, but Account.balance drifted. The
    database does the add, so each posting's delta lands even when they race.

    Deltas are aggregated per account by the caller and applied here in
    ascending account-id order, so two transactions touching the same set of
    accounts take the row locks in the same order and a single call cannot
    deadlock with another. That holds per call, not per transaction: an
    edit's reversal followed by its repost in one transaction can still
    contend with a concurrent edit of the same accounts, which the database
    resolves by failing one of them. COALESCE guards a NULL balance (the
    column is nullable). Behaviour is identical on SQLite, which runs the
    same expression serially.

    A pending `account.balance = x` assignment is flushed first so the UPDATE
    adds to it rather than the expire below discarding it. In-session Account
    objects are then expired, looked up by key rather than by walking the
    identity map (a migration committing mid-bundle can hold tens of
    thousands of objects), so a read later in the same request/session (e.g.
    an API response that returns Account.balance) reflects the new value
    instead of a stale Python copy.
    """
    pending = {aid: d for aid, d in deltas.items() if d != 0}
    if not pending:
        return
    db.flush()
    for account_id in sorted(pending):
        db.execute(
            update(Account)
            .where(Account.id == account_id)
            .values(balance=func.coalesce(Account.balance, 0) + pending[account_id])
            .execution_options(synchronize_session=False)
        )
    # synchronize_session=False leaves loaded objects untouched, so expire the
    # ones we changed: their balance reloads from the row on next access.
    for account_id in pending:
        obj = db.identity_map.get(identity_key(Account, account_id))
        if obj is not None:
            db.expire(obj, ["balance"])


def natural_delta(account: Account, debit, credit) -> Decimal:
    """What a posted line adds to its account's stored balance, in the
    account's natural direction: debit - credit on an asset, expense or
    cost of goods account, credit - debit on the rest. The same rule the
    posting path applies line by line; here for the code that moves or
    recomputes lines after they are posted (#490)."""
    debit = Decimal(str(debit or 0))
    credit = Decimal(str(credit or 0))
    if account.account_type.value in ("asset", "expense", "cogs"):
        return debit - credit
    return credit - debit


def rebuild_stored_balances(db: Session) -> list[dict]:
    """Recompute every account's stored balance from its ledger lines and
    write back the ones that were off, committing when any were.

    The lines are the record; `Account.balance` is a running total kept
    beside them for the Chart of Accounts, the accounts export and the AI
    tools. Before 2.29.0 a reclassify moved the line and left the total on
    the old account (#490), so the books it touched carry totals that
    disagree with the ledger. This puts them back: one grouped sum over
    the lines, one UPDATE per account that differs. Nothing to do on books
    that agree, so it runs at every start and can be asked for any time
    (`POST /api/accounts/rebuild-balances`). Returns the corrections, each
    naming the account, what was stored and what the ledger says.
    """
    totals = {
        account_id: (Decimal(str(dr)), Decimal(str(cr)))
        for account_id, dr, cr in db.query(
            TransactionLine.account_id,
            func.coalesce(func.sum(TransactionLine.debit), 0),
            func.coalesce(func.sum(TransactionLine.credit), 0),
        ).group_by(TransactionLine.account_id)
    }
    corrected = []
    for acct in db.query(Account).order_by(Account.id).all():
        dr, cr = totals.get(acct.id, (Decimal("0"), Decimal("0")))
        ledger = _q(natural_delta(acct, dr, cr))
        stored = _q(acct.balance or 0)
        if ledger == stored:
            continue
        db.execute(
            update(Account)
            .where(Account.id == acct.id)
            .values(balance=ledger)
            .execution_options(synchronize_session=False)
        )
        db.expire(acct, ["balance"])
        corrected.append(
            {
                "account_id": acct.id,
                "account_number": acct.account_number,
                "name": acct.name,
                "was": str(stored),
                "now": str(ledger),
            }
        )
    if corrected:
        db.commit()
    return corrected


def create_journal_entry(
    db: Session,
    txn_date: date,
    description: str,
    lines: list[dict],
    source_type: str = None,
    source_id: int = None,
    reference: str = None,
    bypass_closing_date: bool = False,
    class_id: int = None,
    job_id: int = None,
    *,
    existing_transaction: Transaction = None,
    is_adjusting: bool = False,
    posted_by: str = None,
    source_ref: str = None,
    source_kind: str = None,
) -> Transaction:
    """Create a balanced journal entry.

    lines: [{"account_id": int, "debit": Decimal, "credit": Decimal}, ...]
    Each line must have debit > 0 OR credit > 0, not both. A line may carry
    its own "job_id" / "class_id"; otherwise it inherits the header values,
    so job and class reports can always group on the line. A line's
    "function" (nonprofit: program / management / fundraising) is taken as
    given when the key is present — including an explicit None — and
    otherwise defaulted from the class it lands in.
    Total debits must equal total credits.

    Closing-date enforcement runs here so every JE-posting path inherits it
    (recurring invoices, IIF/QBO imports, inventory hooks, and all route
    handlers). Route handlers also call check_closing_date earlier for better
    UX; the redundancy is intentional. `bypass_closing_date` is an escape
    hatch for operators with no current caller — do not set it in app code.
    """
    if not bypass_closing_date:
        # Local import: closing_date imports the settings model, so importing
        # it at module scope risks a circular import as the model layer grows.
        from app.services.closing_date import check_closing_date

        check_closing_date(db, txn_date)

    # A trust account (#1696) takes a deal's own receipts and payments only,
    # whichever part of the program is posting.
    from app.services.trust import refuse_outside_a_deal

    refuse_outside_a_deal(db, [line.get("account_id") for line in lines], source_type)

    # Every amount in cents before anything is checked or written: the
    # columns hold two decimals, so a journal that balanced on sub-cent
    # values could be stored a cent out (#286) — the stored precision is
    # the one that has to balance.
    lines = [
        {**line, "debit": _q(line.get("debit", 0)), "credit": _q(line.get("credit", 0))}
        for line in lines
    ]

    # Validate individual lines before summing
    for i, line in enumerate(lines):
        debit, credit = line["debit"], line["credit"]
        if debit < 0 or credit < 0:
            raise DataProblem(f"Line {i+1}: debit and credit must be non-negative")
        if debit > 0 and credit > 0:
            raise DataProblem(f"Line {i+1}: a line cannot have both debit and credit")

    total_debit = sum((line["debit"] for line in lines), Decimal("0"))
    total_credit = sum((line["credit"] for line in lines), Decimal("0"))

    if total_debit != total_credit:
        # The sentence a person reads when they save an unbalanced entry
        # (the journal form's own live wording, not "debits=5000, ...").
        raise DataProblem(
            "Debits and credits must be equal: this entry is out of balance "
            f"by ${abs(total_debit - total_credit):,.2f}"
        )

    # Which basis each line counts on (#483): the line's own word, else the
    # entry's kind (an invoice's lines are accrual, a payment's are both).
    # The accrual lines and the cash lines of one entry each balance among
    # themselves, so the accrual reading and the cash reading of the
    # ledger balance as the whole does.
    from app.services.cash_basis import default_basis_for

    default_basis = default_basis_for(source_type)
    for i, line in enumerate(lines):
        basis = line.get("basis") or default_basis
        if basis not in BASES:
            raise DataProblem(f"Line {i+1}: basis must be one of {', '.join(BASES)}")
        line["basis"] = basis
    for basis in (BASIS_ACCRUAL, BASIS_CASH):
        out = sum(
            (
                line["debit"] - line["credit"]
                for line in lines
                if line["basis"] == basis
            ),
            Decimal("0"),
        )
        if out != 0:
            raise DataProblem(
                f"The {basis}-basis lines of this entry are out of balance "
                f"by ${abs(out):,.2f}"
            )

    # Invoice edits retain their header identity after removing old splits.
    # Reject nonempty journals so this path cannot double-post their balances.
    if existing_transaction is not None and (
        db.query(TransactionLine)
        .filter(TransactionLine.transaction_id == existing_transaction.id)
        .execution_options(**{LEDGER_BASIS_OPTION: READ_ALL})
        .first()
        is not None
    ):
        raise DataProblem("Replacement journal must have its old splits removed")

    header = dict(
        date=txn_date,
        description=description,
        source_type=source_type,
        source_id=source_id,
        reference=reference,
        class_id=class_id,
        job_id=job_id,
        # an accountant's adjustment, and who posted the entry (#340, #341)
        is_adjusting=bool(is_adjusting),
        posted_by=posted_by,
    )
    txn = existing_transaction
    if txn is None:
        # an import's key for the row it came from (#663) and the row's own
        # type there, set once
        txn = Transaction(**header, source_ref=source_ref, source_kind=source_kind)
        db.add(txn)
    else:
        for key, value in header.items():
            setattr(txn, key, value)
    db.flush()

    from app.services.classes_service import default_function_of

    fn_cache: dict = {}
    # Aggregate per account, then apply as one atomic SQL update each so a
    # concurrent poster to the same account can't clobber our delta.
    balance_deltas: dict = {}
    for line_data in lines:
        debit = Decimal(str(line_data.get("debit", 0)))
        credit = Decimal(str(line_data.get("credit", 0)))
        if debit == 0 and credit == 0:
            continue

        line_class_id = line_data.get("class_id") or class_id
        if "function" in line_data:
            function = line_data["function"]
        else:
            function = default_function_of(db, line_class_id, fn_cache)

        txn_line = TransactionLine(
            transaction_id=txn.id,
            account_id=line_data["account_id"],
            debit=debit,
            credit=credit,
            description=line_data.get("description", ""),
            job_id=line_data.get("job_id") or job_id,
            class_id=line_class_id,
            function=function,
            cost_code_id=line_data.get("cost_code_id"),
            equipment_id=line_data.get("equipment_id"),
            customer_id=line_data.get("customer_id"),
            cost_type=line_data.get("cost_type")
            or _cost_type_of(db, line_data.get("cost_code_id")),
            is_billable=bool(line_data.get("is_billable", False)),
            basis=line_data["basis"],
            recognizes_invoice_id=line_data.get("recognizes_invoice_id"),
            recognizes_bill_id=line_data.get("recognizes_bill_id"),
        )
        db.add(txn_line)

        # The stored balance is the accrual reading (#483): a cash
        # recognition line never moves it.
        if line_data["basis"] == BASIS_CASH:
            continue
        # Accumulate the balance change in the account's natural direction;
        # the atomic update is applied once per account after the loop.
        account = (
            db.query(Account).filter(Account.id == line_data["account_id"]).first()
        )
        if account:
            if account.account_type.value in ("asset", "expense", "cogs"):
                delta = debit - credit
            else:
                delta = credit - debit
            balance_deltas[account.id] = (
                balance_deltas.get(account.id, Decimal("0")) + delta
            )

    apply_balance_deltas(db, balance_deltas)
    from app.services.cash_filing import note_posting

    note_posting(db, txn)
    return txn


# The control-account resolvers RAISE when the account is missing; they never
# return None (issue #119). A caller that treated None as "skip the journal
# entry" produced a document that looked saved and never reached the books —
# with a trial balance that still balanced, so nothing downstream noticed.
# See app/services/control_accounts.py for the registry and the reasoning.


def get_ar_account_id(db: Session) -> int:
    """Accounts Receivable (1100). Raises MissingControlAccount."""
    return control_accounts.resolve(db, "1100")


def get_default_income_account_id(db: Session) -> int:
    """Default Service Income (4000). Raises MissingControlAccount."""
    return control_accounts.resolve(db, "4000")


def get_sales_tax_account_id(db: Session) -> int:
    """Sales Tax Payable (2200). Raises MissingControlAccount."""
    return control_accounts.resolve(db, "2200")


def get_undeposited_funds_id(db: Session) -> int:
    """Undeposited Funds (1200). Raises MissingControlAccount."""
    return control_accounts.resolve(db, "1200")


def get_ap_account_id(db: Session) -> int:
    """Accounts Payable (2000). Raises MissingControlAccount."""
    return control_accounts.resolve(db, "2000")


def get_checking_account_id(db: Session) -> int:
    """Checking (1000), the default bank for a bill payment that names none.
    Raises MissingControlAccount — a 409 naming the account — rather than
    letting the payment post without a bank (#284: the default lookup
    answered None when 1000 was missing, and the payment, its allocations
    and the bills' balances were committed with no journal behind them)."""
    return control_accounts.resolve(db, "1000")


def get_cc_account_id(db: Session) -> int:
    """Credit Card (2100). Raises MissingControlAccount."""
    return control_accounts.resolve(db, "2100")


def get_opening_balance_equity_id(db: Session) -> int:
    """3900 Opening Balance Equity, created on demand: the offset for a bank
    or card account's opening balance (issue #114).

    Matched by account number first, so a chart that already holds 3900 under
    another name (a renamed account) is reused instead of growing a second
    OBE account beside it. Only an equity 3900 counts: an imported chart may
    use 3900 for something else. QuickBooks' "Opening Bal Equity" is matched
    by name."""
    existing = (
        db.query(Account)
        .filter(
            Account.account_number == "3900",
            Account.account_type == AccountType.EQUITY,
        )
        .first()
    ) or (
        db.query(Account)
        .filter(
            Account.name == "Opening Bal Equity",
            Account.account_type == AccountType.EQUITY,
        )
        .first()
    )
    if existing:
        return existing.id
    # made without its number when the chart's 3900 is something else; then
    # remembered by id, so a rename keeps it (#1432)
    from app.services import system_accounts

    return system_accounts.ensure(db, system_accounts.OPENING_BALANCE_EQUITY).id


def ensure_account(
    db: Session,
    number: str,
    name: str,
    account_type: AccountType,
    detail_type: str | None = None,
) -> Account:
    """Find-or-create a system account by name, keeping the suggested
    number only if the chart hasn't used it (account_number is unique and
    an imported chart may already own 3300 or 6960). Flushes; the caller
    commits.

    Found by name, so a rename makes the next call create a second one: an
    account the app posts to again and again is a role in
    system_accounts.py instead, remembered by id (#1432). This is left for
    a one-time lookup (the default fixed-asset type at company creation).

    ``detail_type`` pins the balance-sheet bucket for an account the number
    and name rule would guess wrong (a retainage or deposit liability is
    Other Current, not the type default); omitted, the insert hook settles
    it from the number and name (``default_detail_type``)."""
    acct = db.query(Account).filter(Account.name == name).first()
    if acct:
        return acct
    taken = db.query(Account.id).filter(Account.account_number == number).first()
    acct = Account(
        name=name,
        account_type=account_type,
        account_number=None if taken else number,
        is_system=True,
        balance=Decimal("0"),
        detail_type=detail_type,
    )
    db.add(acct)
    db.flush()
    return acct


# Nonprofit accounts, created on demand (Settings -> Company Type, or the
# first document that needs them). Numbers follow the seed chart's blocks;
# 4300 is already Labor Income, so in-kind income sits at 4400.
NONPROFIT_ACCOUNTS = (
    ("3300", "Net Assets Without Donor Restrictions", AccountType.EQUITY),
    ("3400", "Net Assets With Donor Restrictions", AccountType.EQUITY),
    ("4400", "In-Kind Contributions", AccountType.INCOME),
    ("6960", "Bad Debt Expense", AccountType.EXPENSE),
)


def ensure_nonprofit_accounts(db: Session) -> dict[str, Account]:
    """Create every nonprofit account that is missing; returns them keyed by
    their suggested number. Idempotent. Each is remembered by id, so a
    renamed one stays the account posted to (#1432)."""
    from app.services import system_accounts

    return {
        number: system_accounts.ensure(db, system_accounts.nonprofit(number))
        for number, _name, _atype in NONPROFIT_ACCOUNTS
    }


def find_nonprofit_account(db: Session, number: str) -> Account | None:
    """The nonprofit account `number` suggests (3300, 3400, ...), found as
    ensure_nonprofit_accounts finds it (under any name it was renamed to,
    #1432), or None while the chart has none. For the reads: a read never
    adds one (#662)."""
    from app.services import system_accounts

    return system_accounts.find(db, system_accounts.nonprofit(number))


def get_net_assets_without_restriction_id(db: Session) -> int:
    return ensure_nonprofit_accounts(db)["3300"].id


def get_net_assets_with_restriction_id(db: Session) -> int:
    return ensure_nonprofit_accounts(db)["3400"].id


def get_in_kind_income_account_id(db: Session) -> int:
    return ensure_nonprofit_accounts(db)["4400"].id


def get_bad_debt_account_id(db: Session) -> int:
    return ensure_nonprofit_accounts(db)["6960"].id


# Construction accounts, created on demand (Settings -> Company Type, or the
# /api/construction/setup route). Retainage and customer-deposit balances
# and the use-tax a contractor self-assesses sit beside the seed chart's
# own blocks; Construction in Progress holds costs on an unbilled job;
# Contract Revenue is where a pay application's billing posts unless its
# schedule-of-values line names another income account.
# Each carries an explicit detail type: the number-and-name rule would call
# a 1xxx asset or 2xxx liability Other Current anyway, but pinning it keeps
# these on the right balance-sheet line whatever the rule does later, and a
# yielded number (the chart already owns 1150) leaves the rule nothing to
# read. The 1360 / 2060 / 2070 / 4060 / 5600 accounts take the WIP schedule's
# posted adjusting entry (over and under billing, the loss provision).
CONSTRUCTION_ACCOUNTS = (
    ("1150", "Retainage Receivable", AccountType.ASSET, "other_current_asset"),
    ("1350", "Construction in Progress", AccountType.ASSET, "other_current_asset"),
    (
        "1360",
        "Costs and Estimated Earnings in Excess of Billings",
        AccountType.ASSET,
        "other_current_asset",
    ),
    ("2050", "Retainage Payable", AccountType.LIABILITY, "other_current_liability"),
    (
        "2060",
        "Billings in Excess of Costs and Estimated Earnings",
        AccountType.LIABILITY,
        "other_current_liability",
    ),
    (
        "2070",
        "Provision for Loss on Uncompleted Contracts",
        AccountType.LIABILITY,
        "other_current_liability",
    ),
    ("2210", "Customer Deposits", AccountType.LIABILITY, "other_current_liability"),
    ("2220", "Use Tax Payable", AccountType.LIABILITY, "other_current_liability"),
    ("4050", "Contract Revenue", AccountType.INCOME, "income"),
    ("4060", "Contract Revenue – WIP Adjustment", AccountType.INCOME, "income"),
    ("5400", "Equipment Cost", AccountType.COGS, "cost_of_goods_sold"),
    ("5500", "Other Job Costs", AccountType.COGS, "cost_of_goods_sold"),
    (
        "5600",
        "Loss on Uncompleted Contracts",
        AccountType.COGS,
        "cost_of_goods_sold",
    ),
)


# The accounts a deal's closing posts to (#1696), made when the first one
# closes. Commissions, referral and franchise fees are what a deal costs, so
# they stand above the line, as a contractor's subcontract costs do.
BROKERAGE_ACCOUNTS = (
    ("4500", "Commission Income", AccountType.INCOME, "income"),
    ("4510", "Agent Charges Income", AccountType.INCOME, "income"),
    ("5700", "Agent Commissions", AccountType.COGS, "cost_of_goods_sold"),
    ("5710", "Referral Fees Paid", AccountType.COGS, "cost_of_goods_sold"),
    ("5720", "Franchise and Deal Fees", AccountType.COGS, "cost_of_goods_sold"),
    # money held for others, and the brokerage's own commission still in it
    (
        "2250",
        "Earnest Money Held in Trust",
        AccountType.LIABILITY,
        "other_current_liability",
    ),
    ("1250", "Commission Due from Trust", AccountType.ASSET, "other_current_asset"),
)


# The construction account a job's deposits post to (#555) and a pay
# application's deposit applied is taken from: 2210 Customer Deposits.
JOB_DEPOSITS_NUMBER = "2210"


def construction_number_of(db: Session, acct) -> str | None:
    """The suggested number of the construction account `acct` is to the
    posting code, or None for any other account: whatever number and name it
    carries now (#1432). A read: nothing is created."""
    from app.services import system_accounts

    role = system_accounts.role_of(db, acct)
    prefix = system_accounts.construction("")
    return role[len(prefix) :] if role and role.startswith(prefix) else None


def ensure_construction_accounts(db: Session) -> dict[str, Account]:
    """Create every construction account that is missing; returns them keyed
    by their suggested number. Idempotent. Each is remembered by id, so a
    renamed one stays the account posted to (#1432)."""
    from app.services import system_accounts

    return {
        number: system_accounts.ensure(db, system_accounts.construction(number))
        for number, _name, _atype, _detail in CONSTRUCTION_ACCOUNTS
    }


def ensure_construction_account(db: Session, number: str) -> Account:
    """One construction account by its suggested number, created if missing,
    without creating the rest."""
    from app.services import system_accounts

    if not any(num == number for num, *_rest in CONSTRUCTION_ACCOUNTS):
        raise KeyError(number)
    return system_accounts.ensure(db, system_accounts.construction(number))


def get_contract_revenue_account_id(db: Session) -> int:
    """4050 Contract Revenue, created on demand: what a schedule-of-values
    line with no revenue account of its own credits."""
    return ensure_construction_accounts(db)["4050"].id
