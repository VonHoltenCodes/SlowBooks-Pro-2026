"""The company type (Settings -> Company Type) and what a company gets when
it is given one.

Settings saves the type, then asks for the type's own accounts
(POST /api/nonprofit/setup-accounts or /api/construction/setup). Those two
routes, + New Company's Company Type and first-run setup's Nonprofit
corporation (#1705) all come through here, so a company made as a nonprofit
has what one switched to it in Settings has.
"""

from sqlalchemy.orm import Session

DEFAULT_COMPANY_TYPE = "business"

# value -> the word Settings, + New Company and the company picker show
COMPANY_TYPES = {
    "business": "Business",
    "nonprofit": "Nonprofit",
    "construction": "Construction",
    # keeps the business words; offers the Brokerage (#1696) and Property
    # Management (#1631) areas
    "real_estate": "Real Estate",
}


# Words a stored type is read as: the leases work first came with a type of
# its own (#1631), which is the Real Estate type's Property Management area.
STORED_AS = {"property_management": "real_estate"}


def set_up_nonprofit(db: Session) -> dict:
    """The net-asset, in-kind and bad-debt accounts, if missing. The caller
    commits."""
    from app.services.accounting import ensure_nonprofit_accounts

    return ensure_nonprofit_accounts(db)


def set_up_construction(db: Session) -> dict:
    """The contractor accounts, the cost types, and the standard cost codes
    and trade packages for a company with none of its own. Commits."""
    from app.models.cost_codes import CostCode
    from app.services.accounting import ensure_construction_accounts
    from app.services.cost_code_catalog import (
        load_standard_catalog,
        seed_trade_packages,
    )
    from app.services.job_costing import (
        ensure_default_cost_types,
        map_construction_cost_types,
    )

    accounts = ensure_construction_accounts(db)
    db.commit()
    ensure_default_cost_types(db)
    # Each cost type with no default account posts to its job-cost account
    # (material 5100, labor 5200, subcontract 5300, equipment 5400, other
    # 5500), so a costed line with no account still lands on the right line.
    map_construction_cost_types(db)
    # Only seed the standard catalog into a company with no codes of its
    # own: the loader skips matching code strings, but a company with a
    # custom chart should not have standard divisions appear beside it.
    if db.query(CostCode).count() == 0:
        load_standard_catalog(db)
        db.commit()
    # Default trade packages, mapped to the sections just seeded — once, only
    # when the company has none yet.
    seed_trade_packages(db)
    db.commit()
    return accounts


def give(db: Session, company_type: str) -> None:
    """Give a company this type: the setting, then what the type sets up,
    in the order Settings does it. The caller commits."""
    from app.services.settings_service import set_setting

    set_setting(db, "company_type", company_type)
    db.flush()
    if company_type == "nonprofit":
        set_up_nonprofit(db)
    elif company_type == "construction":
        set_up_construction(db)


def refusal(company_type: str | None) -> str | None:
    """Why this is not a company type, or None. Empty means the default."""
    if not company_type or company_type in COMPANY_TYPES:
        return None
    return "company_type must be one of: " + ", ".join(sorted(COMPANY_TYPES))
