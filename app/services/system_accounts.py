"""The accounts the app makes for itself on first need, remembered by id (#1432).

Some accounts the app posts to on its own are not numbered control accounts
(control_accounts.py): it makes them the first time a feature needs them,
keeping a suggested number only when the chart has not used it, so an
account may carry its number, another one the person gave it, or none. The
nonprofit net-asset, in-kind and bad-debt accounts, the construction
accounts, the cash-basis unapplied accounts, the payment clearing and
processor-fee accounts, the job-costing applied-cost accounts and an
unnumbered Opening Balance Equity are these ROLES.

They used to be found by their display name. Renaming one in the Chart of
Accounts or by a chart import made the next posting create a second account
under the old name and post there, splitting the balance, while the reports
and Books Check read only the new one.

Each role's account is now remembered by its id in the company's own
settings (`system_account_<role>`), the same storage the chosen clearing and
fee accounts use, so a rename changes only the name. No schema change: the
settings travel with the company file through a backup, a restore and an
accountant's copy, and each company file on a server has its own.

Adoption, for a company made before this: the first time a role is needed,
the account the app found by name until now (the role's original name,
preferring one of the role's type, lowest id first) becomes the role's
account, whoever made it, so posting goes on exactly where it went. A rename
of that account before then records it first (the Account hook in
app/models/accounts.py calls `record_before_rename`), so the old name never
has to be found again. Nothing is renamed, merged or moved.

Deleting one: an account with postings is refused as every account is
(Chart of Accounts); an empty one may go, its record goes with it
(`forget_deleted`), and the next need makes it again.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.models.accounts import Account, AccountType

SETTING_PREFIX = "system_account_"


@dataclass(frozen=True)
class Role:
    number: str  # the suggested number, kept only when the chart has it free
    name: str  # the name it is made under, and the one it was found by
    account_type: AccountType
    detail_type: str | None = None
    # the applied-cost accounts were never marked as the software's own
    is_system: bool = True


@lru_cache(maxsize=1)
def roles() -> dict[str, Role]:
    """Every role, keyed by the name its record is stored under. Built on
    first use from the feature modules' own tables, so a role and the
    feature that posts to it cannot drift apart."""
    from app.services.accounting import (
        BROKERAGE_ACCOUNTS,
        CONSTRUCTION_ACCOUNTS,
        NONPROFIT_ACCOUNTS,
    )
    from app.services.cash_basis import UNAPPLIED_EXPENSE, UNAPPLIED_INCOME
    from app.services.job_costing import JOB_COSTS_FALLBACK, OFFSET_ACCOUNTS
    from app.services.payments.clearing import (
        CLEARING_ACCOUNTS,
        FEE_ACCOUNT_NAME,
        FEE_ACCOUNT_NUMBER,
    )

    out: dict[str, Role] = {}
    for number, name, atype in NONPROFIT_ACCOUNTS:
        out[nonprofit(number)] = Role(number, name, atype)
    for number, name, atype, detail in CONSTRUCTION_ACCOUNTS:
        out[construction(number)] = Role(number, name, atype, detail)
    for number, name, atype, detail in BROKERAGE_ACCOUNTS:
        out[brokerage(number)] = Role(number, name, atype, detail)
    out[UNAPPLIED_INCOME_ROLE] = Role(*UNAPPLIED_INCOME)
    out[UNAPPLIED_EXPENSE_ROLE] = Role(*UNAPPLIED_EXPENSE)
    for provider, (number, name) in CLEARING_ACCOUNTS.items():
        out[clearing(provider)] = Role(
            number, name, AccountType.ASSET, "other_current_asset"
        )
    out[FEE_ROLE] = Role(FEE_ACCOUNT_NUMBER, FEE_ACCOUNT_NAME, AccountType.EXPENSE)
    out[OPENING_BALANCE_EQUITY] = Role(
        "3900", "Opening Balance Equity", AccountType.EQUITY
    )
    for key, name, atype, number in OFFSET_ACCOUNTS:
        out[key] = Role(number, name, atype, is_system=False)
    name, atype, number = JOB_COSTS_FALLBACK
    out[JOB_COSTS] = Role(number, name, atype, is_system=False)
    return out


def nonprofit(number: str) -> str:
    return f"nonprofit_{number}"


def construction(number: str) -> str:
    return f"construction_{number}"


def brokerage(number: str) -> str:
    return f"brokerage_{number}"


def clearing(provider: str) -> str:
    return f"{provider}_clearing"


UNAPPLIED_INCOME_ROLE = "unapplied_cash_income"
UNAPPLIED_EXPENSE_ROLE = "unapplied_cash_expense"
FEE_ROLE = "merchant_fees"
OPENING_BALANCE_EQUITY = "opening_balance_equity"
JOB_COSTS = "job_costs"


def setting_key(role: str) -> str:
    return SETTING_PREFIX + role


def _recorded(db: Session, role: str) -> Account | None:
    """The account recorded for the role, or None (none recorded, or the
    record names an account no longer there)."""
    from app.services.settings_service import get_setting_raw

    raw = get_setting_raw(db, setting_key(role))
    try:
        account_id = int(raw) if raw else None
    except (TypeError, ValueError):
        return None
    return db.get(Account, account_id) if account_id else None


def _by_original_name(db: Session, spec: Role) -> Account | None:
    """The account the app found by name before #1432: the role's original
    name, one of the role's type first, then the oldest. Reads only."""
    return (
        db.query(Account)
        .filter(Account.name == spec.name)
        .order_by(
            case((Account.account_type == spec.account_type, 0), else_=1),
            Account.id,
        )
        .first()
    )


def find(db: Session, role: str) -> Account | None:
    """The role's account if the chart has one, creating and recording
    nothing: for the reports and checks that read it."""
    return _recorded(db, role) or _by_original_name(db, roles()[role])


def ensure(db: Session, role: str) -> Account:
    """The role's account: the recorded one, else the one found by its
    original name (adopted: recorded from now on), else a new one under that
    name, keeping the suggested number only if the chart has not used it.
    Flushes; the caller commits."""
    from app.services.settings_service import set_setting

    acct = _recorded(db, role)
    if acct is not None:
        return acct
    spec = roles()[role]
    acct = _by_original_name(db, spec)
    if acct is None:
        taken = (
            db.query(Account.id).filter(Account.account_number == spec.number).first()
        )
        acct = Account(
            name=spec.name,
            account_type=spec.account_type,
            account_number=None if taken else spec.number,
            is_system=spec.is_system,
            detail_type=spec.detail_type,
            balance=Decimal("0"),
        )
        db.add(acct)
        db.flush()
    set_setting(db, setting_key(role), str(acct.id))
    db.flush()
    return acct


def role_of(db: Session, acct) -> str | None:
    """The role `acct` holds, or None: the one it is recorded for, else one
    with no record whose original name it carries and that `find` would
    pick. A read."""
    if acct is None or getattr(acct, "id", None) is None:
        return None
    from app.models.settings import Settings

    recorded = dict(
        db.query(Settings.key, Settings.value).filter(
            Settings.key.like(SETTING_PREFIX + "%")
        )
    )
    for role, spec in roles().items():
        value = recorded.get(setting_key(role))
        if value == str(acct.id):
            return role
        if acct.name != spec.name:
            continue
        if _recorded(db, role) is None:
            found = _by_original_name(db, spec)
            if found is not None and found.id == acct.id:
                return role
    return None


# ── the Account hooks (app/models/accounts.py) ─────────────────────────────


def record_before_rename(connection, acct, old_name: str) -> None:
    """Before `acct` is renamed from `old_name`: when it is the account a
    role with no record would find by that name, record it now, so the role
    keeps it under its new name. Runs inside the flush, on its connection."""
    from app.models.settings import Settings

    settings = Settings.__table__
    accounts = Account.__table__
    for role, spec in roles().items():
        if spec.name != old_name:
            continue
        key = setting_key(role)
        row = connection.execute(
            select(settings.c.id, settings.c.value).where(settings.c.key == key)
        ).first()
        if row is not None and row.value:
            try:
                still_there = connection.execute(
                    select(accounts.c.id).where(accounts.c.id == int(row.value))
                ).first()
            except (TypeError, ValueError):
                still_there = None
            if still_there is not None:
                continue
        # the account the name finds now: the UPDATE has not run yet
        first = connection.execute(
            select(accounts.c.id)
            .where(accounts.c.name == old_name)
            .order_by(
                case((accounts.c.account_type == spec.account_type, 0), else_=1),
                accounts.c.id,
            )
            .limit(1)
        ).first()
        if first is None or first.id != acct.id:
            continue
        if row is None:
            connection.execute(settings.insert().values(key=key, value=str(acct.id)))
        else:
            connection.execute(
                settings.update()
                .where(settings.c.id == row.id)
                .values(value=str(acct.id))
            )


def forget_deleted(connection, account_id: int) -> None:
    """After an account is deleted: drop any role's record of it, so the
    next need finds or makes the role's account afresh."""
    from app.models.settings import Settings

    settings = Settings.__table__
    connection.execute(
        settings.delete().where(
            settings.c.key.like(SETTING_PREFIX + "%"),
            settings.c.value == str(account_id),
        )
    )


# ── an older version's split, as Books Check notes it ──────────────────────
#
# Before #1432 a rename made the next posting create a second account under
# the role's original name, and the app has posted there since: the older
# account keeps what was posted before the rename, and the app's own reads
# for the role take only the second. Books Check says so (and nothing more:
# nothing is merged, moved or re-posted).
#
# The evidence is the app's own postings for the role: the source types its
# posting code stamps on those entries, on the side the role takes. An
# account that carries them and is not the role's account, looks like the
# one the app made for the role (the role's type, made by the software, the
# role's suggested number or none) and is older than the role's account is
# the older half of a split. A name alone, or "made later", is never
# evidence: a person's own account may carry any name, and an account made
# without its number because the chart had used it is ordinary.


@dataclass(frozen=True)
class Evidence:
    """What the app's own posting for a role looks like on the ledger."""

    # the role in plain words, for the Books Check sentence
    words: str
    # the source types the posting code stamps on its entries
    sources: tuple[str, ...]
    # the side the role's account takes on them; None: either
    side: str | None
    # only cash-basis lines that recognize no invoice or bill (the
    # unapplied remainder a payment writes on the cash basis)
    cash_unlinked: bool = False


# Every detected role, by the code that posts to it.
EVIDENCE: dict[str, Evidence] = {
    # services/nonprofit.post_release: Dr 3400 / Cr 3300
    nonprofit("3300"): Evidence(
        "the net assets without donor restrictions a release moves in",
        ("restriction_release",),
        "credit",
    ),
    nonprofit("3400"): Evidence(
        "the net assets with donor restrictions a release moves out",
        ("restriction_release",),
        "debit",
    ),
    # services/in_kind.post_in_kind_gift: the gift's income credit
    nonprofit("4400"): Evidence("in-kind gifts", ("in_kind_gift",), "credit"),
    # routes/invoices/lifecycle._post_write_off: a credit memo, Dr Bad Debt
    nonprofit("6960"): Evidence("invoice write-offs", ("credit_memo",), "debit"),
    # routes/pay_applications: Dr 1150 for the retainage held
    construction("1150"): Evidence(
        "the retainage held on pay applications",
        ("invoice", "invoice_edit"),
        "debit",
    ),
    # services/wip_posting: the WIP schedule's adjusting entry
    construction("1360"): Evidence(
        "the WIP schedule's under billings", ("wip_adjustment",), "debit"
    ),
    # routes/bills and routes/purchase_orders: Cr 2050 for the retainage held
    construction("2050"): Evidence(
        "the retainage held from subcontractors' bills",
        ("bill", "bill_edit"),
        "credit",
    ),
    construction("2060"): Evidence(
        "the WIP schedule's over billings", ("wip_adjustment",), "credit"
    ),
    construction("2070"): Evidence(
        "the WIP schedule's provision for losses", ("wip_adjustment",), "credit"
    ),
    # routes/jobs: a job deposit, Cr 2210
    construction("2210"): Evidence(
        "customer deposits on jobs", ("job_deposit",), "credit"
    ),
    # services/purchase_posting.use_tax_lines, on a bill: Cr 2220
    construction("2220"): Evidence(
        "the use tax accrued on purchases", ("bill", "bill_edit"), "credit"
    ),
    # routes/pay_applications and services/contracts: Cr 4050 on the invoice
    construction("4050"): Evidence(
        "the contract revenue pay applications bill",
        ("invoice", "invoice_edit"),
        "credit",
    ),
    construction("4060"): Evidence(
        "the WIP schedule's revenue adjustment", ("wip_adjustment",), None
    ),
    construction("5600"): Evidence(
        "the WIP schedule's loss on uncompleted contracts",
        ("wip_adjustment",),
        "debit",
    ),
    # services/brokerage_closing: a deal's closing entry and its bills
    brokerage("4500"): Evidence(
        "the commissions deals bring in", ("commission_closing",), "credit"
    ),
    brokerage("4510"): Evidence(
        "the charges taken out of agents' commissions",
        ("commission_closing",),
        "credit",
    ),
    # services/trust: money taken in for others, and a commission moved out
    brokerage("2250"): Evidence(
        "the money held in trust for others", ("trust_receipt",), "credit"
    ),
    brokerage("1250"): Evidence(
        "the commissions still to come out of trust", ("trust_commission",), "credit"
    ),
    # services/cash_basis: a payment's unapplied remainder, and its apply
    UNAPPLIED_INCOME_ROLE: Evidence(
        "customer payments not yet applied, on the cash basis",
        (
            "payment",
            "payment_apply",
            "payment_refund",
            "credit_memo_refund",
            "payment_return",
        ),
        None,
        cash_unlinked=True,
    ),
    UNAPPLIED_EXPENSE_ROLE: Evidence(
        "bill payments not yet applied, on the cash basis",
        ("bill_payment",),
        None,
        cash_unlinked=True,
    ),
}

_COST_TYPE = (
    "the app posts to it through each cost type's own account, which a "
    "person may point at any account, so a job cost entry there does not "
    "show which account the app made"
)
_CHOSEN = (
    "Settings lets a person choose the account for each provider, and a "
    "choice changed over time leaves the provider's postings on more than "
    "one account with no split"
)

_DEAL_BILL = (
    "a deal's closing posts to it mostly through the agents' and outside "
    "brokerages' bills, and a bill entered by hand may use any account, so a "
    "bill there does not show which account the app made"
)

# Every other role, and why its postings cannot tell a split.
NOT_DETECTED: dict[str, str] = {
    construction("1350"): "the app makes it at setup but never posts to it",
    construction("5400"): _COST_TYPE,
    construction("5500"): _COST_TYPE,
    "applied_labor": _COST_TYPE,
    "applied_burden": _COST_TYPE,
    "applied_equipment": _COST_TYPE,
    "applied_overhead": _COST_TYPE,
    JOB_COSTS: _COST_TYPE,
    brokerage("5700"): _DEAL_BILL,
    brokerage("5710"): _DEAL_BILL,
    brokerage("5720"): _DEAL_BILL,
    clearing("stripe"): _CHOSEN,
    clearing("paypal"): _CHOSEN,
    clearing("square"): _CHOSEN,
    FEE_ROLE: _CHOSEN,
    OPENING_BALANCE_EQUITY: (
        "opening balances go to the chart's 3900 or an account named Opening "
        "Bal Equity before this role, so they sit on more than one equity "
        "account with no split"
    ),
}


@dataclass
class Split:
    role: str
    older: Account  # the renamed account, holding the postings before
    current: Account  # the role's account, the one the app posts to now


@dataclass
class WrongType:
    role: str
    account: Account


def _role_accounts(db: Session) -> tuple[dict[str, Account], dict[str, int]]:
    """({role: its account, as `find` reads it}, {role: recorded id}), in
    two queries for every role. A read."""
    from app.models.settings import Settings

    recorded: dict[str, int] = {}
    for key, value in db.query(Settings.key, Settings.value).filter(
        Settings.key.like(SETTING_PREFIX + "%")
    ):
        try:
            recorded[key[len(SETTING_PREFIX) :]] = int(value)
        except (TypeError, ValueError):
            continue
    specs = roles()
    names = {spec.name for spec in specs.values()}
    rows = (
        db.query(Account)
        .filter(or_(Account.id.in_(set(recorded.values())), Account.name.in_(names)))
        .all()
    )
    by_id = {a.id: a for a in rows}
    out: dict[str, Account] = {}
    for role, spec in specs.items():
        acct = by_id.get(recorded.get(role))
        if acct is None:
            named = [a for a in rows if a.name == spec.name]
            named.sort(key=lambda a: (a.account_type != spec.account_type, a.id))
            acct = named[0] if named else None
        if acct is not None:
            out[role] = acct
    return out, recorded


def _evidence_by_account(db: Session, as_of) -> dict[int, list[tuple]]:
    """{account id: [(source type, cash and unlinked, debits, credits)]}
    for every line an EVIDENCE source type wrote to `as_of`, and for money on
    no document yet, which only the cash reading shows: a grouped query of
    each."""
    from app.models.transactions import (
        BASIS_CASH,
        LEDGER_BASIS_OPTION,
        READ_ACCRUAL,
        READ_CASH,
        Transaction,
        TransactionLine,
    )

    sources = sorted({s for ev in EVIDENCE.values() for s in ev.sources})
    unlinked = (
        TransactionLine.basis == BASIS_CASH,
        TransactionLine.recognizes_invoice_id.is_(None),
        TransactionLine.recognizes_bill_id.is_(None),
    )
    out: dict[int, list[tuple]] = {}
    for reading, only in ((READ_ACCRUAL, ()), (READ_CASH, unlinked)):
        rows = (
            db.query(
                TransactionLine.account_id,
                Transaction.source_type,
                func.coalesce(func.sum(TransactionLine.debit), 0),
                func.coalesce(func.sum(TransactionLine.credit), 0),
            )
            .join(Transaction, TransactionLine.transaction_id == Transaction.id)
            .filter(
                Transaction.source_type.in_(sources), Transaction.date <= as_of, *only
            )
            .group_by(TransactionLine.account_id, Transaction.source_type)
            .execution_options(**{LEDGER_BASIS_OPTION: reading})
        )
        for account_id, source, debits, credits in rows:
            out.setdefault(account_id, []).append(
                (source, bool(only), Decimal(str(debits)), Decimal(str(credits)))
            )
    return out


def _carries(groups: list[tuple], ev: Evidence) -> bool:
    """True when the lines grouped for an account include the app's own
    posting for the role `ev` describes."""
    for source, cash_unlinked, debits, credits in groups:
        if source not in ev.sources:
            continue
        if ev.cash_unlinked and not cash_unlinked:
            continue
        if ev.side == "debit" and debits <= 0:
            continue
        if ev.side == "credit" and credits <= 0:
            continue
        if ev.side is None and debits <= 0 and credits <= 0:
            continue
        return True
    return False


def _made_for(acct: Account, spec: Role, current: Account) -> bool:
    """`acct` looks like the account the app made for the role before
    `current`: the role's type, made by the software, the role's suggested
    number or none, and older."""
    return (
        acct.account_type == spec.account_type
        and bool(acct.is_system) == spec.is_system
        and acct.account_number in (spec.number, None, "")
        and acct.id < current.id
    )


def findings(db: Session, as_of) -> tuple[list[Split], list[WrongType]]:
    """The splits an older version left (the role's account beside an older
    one carrying the role's own postings) and the role accounts of a type
    the role cannot be (a person's own same-named account of another type
    the app posts to), as of `as_of`. Reads only: records, adopts and makes
    nothing; five queries whatever the size of the books."""
    specs = roles()
    accounts, recorded = _role_accounts(db)
    taken = {a.id for a in accounts.values()} | set(recorded.values())
    evidence = _evidence_by_account(db, as_of)
    others = [i for i in evidence if i not in taken]
    candidates = (
        {a.id: a for a in db.query(Account).filter(Account.id.in_(others))}
        if others
        else {}
    )
    found: dict[int, list[Split]] = {}
    wrong: list[WrongType] = []
    for role, ev in EVIDENCE.items():
        spec, current = specs[role], accounts.get(role)
        if current is None:
            continue
        if (
            current.account_type != spec.account_type
            and recorded.get(role) == current.id
            and _carries(evidence.get(current.id, []), ev)
        ):
            wrong.append(WrongType(role, current))
        for acct_id, acct in candidates.items():
            if _made_for(acct, spec, current) and _carries(evidence[acct_id], ev):
                found.setdefault(acct_id, []).append(Split(role, acct, current))
    splits: list[Split] = []
    for acct_id, matched in found.items():
        # an account with no number whose postings fit two roles (2050 and
        # 2220 both take a bill's credit) cannot say which it was: left out
        if len(matched) > 1 and not candidates[acct_id].account_number:
            continue
        splits.extend(matched)
    splits.sort(key=lambda s: (list(EVIDENCE).index(s.role), s.older.id))
    return splits, wrong
