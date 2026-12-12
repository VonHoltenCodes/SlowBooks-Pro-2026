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

from sqlalchemy import case, select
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
    from app.services.accounting import CONSTRUCTION_ACCOUNTS, NONPROFIT_ACCOUNTS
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
