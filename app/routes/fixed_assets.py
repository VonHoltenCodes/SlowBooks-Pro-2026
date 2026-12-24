# ============================================================================
# Fixed assets — types, register, depreciation runs, disposal, CSV import,
# and the reconciliation report.
# ============================================================================

from datetime import date
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import Field, field_validator
from app.schemas.common import StrictModel, WholeCents
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes._helpers import reject_null_updates
from app.models.fixed_assets import (
    DepreciationMethod,
    FixedAsset,
    FixedAssetStatus,
    FixedAssetType,
)
from app.services.fixed_assets import (
    acquisition_transactions,
    book_value,
    books_cover,
    check_amounts,
    dispose_asset,
    import_assets_csv,
    next_asset_number,
    post_acquisition,
    run_depreciation,
)
from app.services.bank_register import money_text
from app.services.upload_limits import read_limited

router = APIRouter(prefix="/api/fixed-assets", tags=["fixed_assets"])


# ── Schemas ──────────────────────────────────────────────────────────────


class AssetTypeCreate(StrictModel):
    name: str
    description: Optional[str] = None
    asset_account_id: Optional[int] = None
    accumulated_depreciation_account_id: Optional[int] = None
    depreciation_expense_account_id: Optional[int] = None
    depreciation_method: DepreciationMethod = DepreciationMethod.STRAIGHT_LINE
    effective_life_years: Optional[Decimal] = None
    annual_rate: Optional[Decimal] = None


class AssetTypeUpdate(AssetTypeCreate):
    name: Optional[str] = None
    is_active: Optional[bool] = None
    depreciation_method: Optional[DepreciationMethod] = None


class AssetAcquisition(StrictModel):
    """How the purchase reaches the books (services/fixed_assets.py):
    paid_from a bank or card `account_id` (with a check or `reference`);
    opening_balance for an asset owned before the books began (`as_of` the
    day they began, `accumulated_depreciation` taken by then); a `bill_id`
    or `expense_id` already entered; or in_books (nothing posts)."""

    method: Literal["paid_from", "opening_balance", "bill", "expense", "in_books"]
    account_id: Optional[int] = None
    reference: Optional[str] = Field(None, max_length=100)
    as_of: Optional[date] = None
    # in whole cents: 10.005 was posted as 10.01 without a word (#1442)
    accumulated_depreciation: WholeCents("Depreciation already taken") = Decimal("0")
    bill_id: Optional[int] = None
    expense_id: Optional[int] = None


class AssetCreate(StrictModel):
    name: str
    asset_type_id: int
    purchase_date: date
    purchase_price: WholeCents("A purchase price")
    salvage_value: WholeCents("A salvage value") = Decimal("0")
    description: Optional[str] = None
    # The register form always says; an API caller that doesn't gets the
    # old behaviour (nothing posted), as the CSV import does.
    acquisition: Optional[AssetAcquisition] = None


class AssetUpdate(StrictModel):
    name: Optional[str] = None
    asset_type_id: Optional[int] = None
    purchase_date: Optional[date] = None
    purchase_price: Optional[WholeCents("A purchase price")] = None
    salvage_value: Optional[WholeCents("A salvage value")] = None
    description: Optional[str] = None


class DepreciationRunRequest(StrictModel):
    run_date: date


class DisposalRequest(StrictModel):
    disposal_date: date
    proceeds: WholeCents("The proceeds amount") = Decimal("0")
    deposit_account_id: int

    # a minus made an entry that did not balance, a 500 (#1442)
    @field_validator("proceeds")
    @classmethod
    def _not_negative(cls, v):
        if v is not None and v < 0:
            raise ValueError("The proceeds can't be negative.")
        return v


def _type_payload(t: FixedAssetType) -> dict:
    return {
        "id": t.id,
        "name": t.name,
        "description": t.description,
        "asset_account_id": t.asset_account_id,
        "accumulated_depreciation_account_id": t.accumulated_depreciation_account_id,
        "depreciation_expense_account_id": t.depreciation_expense_account_id,
        "depreciation_method": t.depreciation_method.value,
        "effective_life_years": (
            float(t.effective_life_years) if t.effective_life_years else None
        ),
        "annual_rate": float(t.annual_rate) if t.annual_rate else None,
        "is_active": t.is_active,
    }


def _asset_payload(a: FixedAsset, posted: dict | None = None) -> dict:
    return {
        "id": a.id,
        "asset_number": a.asset_number,
        "name": a.name,
        "asset_type_id": a.asset_type_id,
        "asset_type_name": a.asset_type.name if a.asset_type else None,
        "status": a.status.value,
        "purchase_date": a.purchase_date.isoformat(),
        "purchase_price": float(a.purchase_price),
        "salvage_value": float(a.salvage_value or 0),
        "accumulated_depreciation": float(a.accumulated_depreciation or 0),
        "book_value": float(book_value(a)),
        "last_depreciation_date": (
            a.last_depreciation_date.isoformat() if a.last_depreciation_date else None
        ),
        "disposal_date": a.disposal_date.isoformat() if a.disposal_date else None,
        "disposal_proceeds": (
            float(a.disposal_proceeds) if a.disposal_proceeds is not None else None
        ),
        "description": a.description,
        # the purchase is in the books (a posting made for this asset)
        "posted": a.id in (posted if posted is not None else {}),
    }


def _payloads(db: Session, assets: list) -> list[dict]:
    posted = acquisition_transactions(db, [a.id for a in assets])
    return [_asset_payload(a, posted) for a in assets]


# ── Asset types ──────────────────────────────────────────────────────────


@router.get("/types")
def list_types(include_inactive: bool = False, db: Session = Depends(get_db)):
    # The company's own types. A new company gets the default one at setup,
    # books from before 2.9.0 got it from the migration; a read never makes
    # it (#662).
    q = db.query(FixedAssetType)
    if not include_inactive:
        q = q.filter(FixedAssetType.is_active.is_(True))
    return [_type_payload(t) for t in q.order_by(FixedAssetType.name).all()]


@router.post("/types", status_code=201)
def create_type(data: AssetTypeCreate, db: Session = Depends(get_db)):
    if db.query(FixedAssetType).filter(FixedAssetType.name == data.name).first():
        raise HTTPException(status_code=409, detail="Asset type already exists")
    row = FixedAssetType(**data.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return _type_payload(row)


@router.put("/types/{type_id}")
def update_type(type_id: int, data: AssetTypeUpdate, db: Session = Depends(get_db)):
    row = db.get(FixedAssetType, type_id)
    if not row:
        raise HTTPException(status_code=404, detail="Asset type not found")
    for key, value in reject_null_updates(
        FixedAssetType, data.model_dump(exclude_unset=True)
    ).items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return _type_payload(row)


# ── Assets ───────────────────────────────────────────────────────────────


@router.get("")
def list_assets(include_disposed: bool = True, db: Session = Depends(get_db)):
    q = db.query(FixedAsset)
    if not include_disposed:
        q = q.filter(FixedAsset.status == FixedAssetStatus.REGISTERED)
    return _payloads(db, q.order_by(FixedAsset.asset_number).all())


@router.get("/{asset_id}")
def get_asset(asset_id: int, db: Session = Depends(get_db)):
    asset = db.get(FixedAsset, asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    return _payloads(db, [asset])[0]


@router.post("", status_code=201)
def create_asset(data: AssetCreate, db: Session = Depends(get_db)):
    if not db.get(FixedAssetType, data.asset_type_id):
        raise HTTPException(status_code=404, detail="Asset type not found")
    check_amounts(data.purchase_price, data.salvage_value)
    asset = FixedAsset(
        asset_number=next_asset_number(db),
        **data.model_dump(exclude={"acquisition"}),
    )
    db.add(asset)
    db.flush()
    if data.acquisition is not None:
        # A refusal here leaves nothing behind: the asset row goes with it.
        post_acquisition(db, asset, data.acquisition)
    db.commit()
    db.refresh(asset)
    return _payloads(db, [asset])[0]


@router.post("/{asset_id}/post-purchase")
def post_purchase(asset_id: int, data: AssetAcquisition, db: Session = Depends(get_db)):
    """Put the purchase of an asset registered before it was asked for —
    or registered as already in the books when it wasn't — in the books."""
    asset = db.get(FixedAsset, asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    if asset.status == FixedAssetStatus.DISPOSED:
        raise HTTPException(status_code=400, detail="Disposed assets are read-only")
    if asset.id in acquisition_transactions(db, [asset.id]):
        raise HTTPException(
            status_code=400, detail="This asset's purchase is already in the books."
        )
    if data.method == "in_books":
        raise HTTPException(status_code=400, detail="Choose how it was paid for.")
    atype = asset.asset_type
    if atype and atype.asset_account_id:
        covered, held, _ = books_cover(db, atype.asset_account_id)
        if covered:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"The asset account already holds {money_text(held)}, enough for "
                    "every asset registered to it. Posting this purchase would count "
                    "it twice."
                ),
            )
    post_acquisition(db, asset, data)
    db.commit()
    db.refresh(asset)
    return _payloads(db, [asset])[0]


@router.put("/{asset_id}")
def update_asset(asset_id: int, data: AssetUpdate, db: Session = Depends(get_db)):
    asset = db.get(FixedAsset, asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    if asset.status == FixedAssetStatus.DISPOSED:
        raise HTTPException(status_code=400, detail="Disposed assets are read-only")
    fields = reject_null_updates(FixedAsset, data.model_dump(exclude_unset=True))
    if "purchase_price" in fields or "salvage_value" in fields:
        check_amounts(
            fields.get("purchase_price", asset.purchase_price),
            fields.get("salvage_value", asset.salvage_value),
        )
    posted_fields = {
        key
        for key in ("purchase_price", "purchase_date", "asset_type_id")
        if key in fields and fields[key] != getattr(asset, key)
    }
    if posted_fields and asset.id in acquisition_transactions(db, [asset.id]):
        raise HTTPException(
            status_code=400,
            detail=(
                "This asset's purchase is posted to the books, so its price, "
                "purchase date and type can't change here. Post a correcting "
                "journal entry, or dispose of it and register it again."
            ),
        )
    for key, value in fields.items():
        setattr(asset, key, value)
    db.commit()
    db.refresh(asset)
    return _payloads(db, [asset])[0]


# ── Operations ───────────────────────────────────────────────────────────


@router.post("/run-depreciation")
def depreciation_run(data: DepreciationRunRequest, db: Session = Depends(get_db)):
    return run_depreciation(db, data.run_date)


@router.post("/{asset_id}/dispose")
def dispose(asset_id: int, data: DisposalRequest, db: Session = Depends(get_db)):
    asset = db.get(FixedAsset, asset_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    return dispose_asset(
        db, asset, data.disposal_date, data.proceeds, data.deposit_account_id
    )


@router.post("/import-csv")
async def import_csv(file: UploadFile = File(...), db: Session = Depends(get_db)):
    content = await read_limited(file, label="Asset CSV")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1")
    return import_assets_csv(db, text)


@router.get("/reports/reconciliation")
def reconciliation(db: Session = Depends(get_db)):
    """Fixed Asset Reconciliation: register totals per type (cost,
    accumulated, book value) and direct comparison against mapped GL accounts."""
    from sqlalchemy import func as sqlfunc

    from app.models.accounts import Account
    from app.models.transactions import Transaction, TransactionLine
    from app.services.account_label import label_for

    all_types = db.query(FixedAssetType).order_by(FixedAssetType.name).all()
    rows = []
    cost_by_acct: dict[int, Decimal] = {}
    accum_by_acct: dict[int, Decimal] = {}
    last_depr_dates = []
    for t in all_types:
        assets = [a for a in t.assets if a.status == FixedAssetStatus.REGISTERED]
        cost = sum(Decimal(str(a.purchase_price)) for a in assets)
        accum = sum(Decimal(str(a.accumulated_depreciation or 0)) for a in assets)
        for a in assets:
            if a.last_depreciation_date:
                last_depr_dates.append(a.last_depreciation_date)
        if t.asset_account_id:
            cost_by_acct[t.asset_account_id] = (
                cost_by_acct.get(t.asset_account_id, Decimal("0")) + cost
            )
        if t.accumulated_depreciation_account_id:
            accum_by_acct[t.accumulated_depreciation_account_id] = (
                accum_by_acct.get(t.accumulated_depreciation_account_id, Decimal("0"))
                + accum
            )
        rows.append(
            {
                "asset_type": t.name,
                "asset_count": len(assets),
                "cost": float(cost),
                "accumulated_depreciation": float(accum),
                "book_value": float(cost - accum),
            }
        )

    register_last_depr = max(last_depr_dates) if last_depr_dates else None
    all_acct_ids = sorted(set(cost_by_acct) | set(accum_by_acct))
    acct_map = (
        {a.id: a for a in db.query(Account).filter(Account.id.in_(all_acct_ids)).all()}
        if all_acct_ids
        else {}
    )
    gl_net_by_acct: dict[int, Decimal] = {}
    gl_cutoff_by_acct: dict[int, Decimal] = {}
    if all_acct_ids:
        for aid, net_val in (
            db.query(
                TransactionLine.account_id,
                sqlfunc.coalesce(
                    sqlfunc.sum(TransactionLine.debit - TransactionLine.credit), 0
                ),
            )
            .filter(TransactionLine.account_id.in_(all_acct_ids))
            .group_by(TransactionLine.account_id)
            .all()
        ):
            gl_net_by_acct[aid] = Decimal(str(net_val or 0))
        if register_last_depr is not None:
            # A run's entry is dated the day it was run, which can be after
            # the day the assets are depreciated through (#1802): the ledger
            # is read to the later of the two, so the run's own entry is in.
            last_entry = (
                db.query(sqlfunc.max(Transaction.date))
                .filter(Transaction.source_type == "depreciation")
                .scalar()
            )
            gl_cutoff = max(register_last_depr, last_entry or register_last_depr)
            for aid, net_val in (
                db.query(
                    TransactionLine.account_id,
                    sqlfunc.coalesce(
                        sqlfunc.sum(TransactionLine.debit - TransactionLine.credit), 0
                    ),
                )
                .join(Transaction, Transaction.id == TransactionLine.transaction_id)
                .filter(
                    TransactionLine.account_id.in_(all_acct_ids),
                    Transaction.date <= gl_cutoff,
                )
                .group_by(TransactionLine.account_id)
                .all()
            ):
                gl_cutoff_by_acct[aid] = Decimal(str(net_val or 0))

    gl_accounts = []
    gl_total_cost = Decimal("0")
    gl_total_accum = Decimal("0")
    for aid in sorted(cost_by_acct):
        a = acct_map.get(aid)
        reg_val = cost_by_acct[aid]
        gl_val = gl_net_by_acct.get(aid, Decimal("0"))
        gl_total_cost += gl_val
        gl_accounts.append(
            {
                "kind": "Cost",
                "account_number": a.account_number if a else str(aid),
                "account_name": a.name if a else "",
                "account_label": label_for(a, db) if a else str(aid),
                "register_amount": float(reg_val),
                "gl_balance": float(gl_val),
                "variance": float(gl_val - reg_val),
                "gl_at_last_depr": float(gl_cutoff_by_acct.get(aid, gl_val)),
            }
        )
    for aid in sorted(accum_by_acct):
        a = acct_map.get(aid)
        reg_val = accum_by_acct[aid]
        # Accumulated depreciation is credit-normal (negative debit - credit)
        gl_val = -gl_net_by_acct.get(aid, Decimal("0"))
        gl_cutoff_val = -gl_cutoff_by_acct.get(
            aid, gl_net_by_acct.get(aid, Decimal("0"))
        )
        gl_total_accum += gl_val
        gl_accounts.append(
            {
                "kind": "Accumulated depreciation",
                "account_number": a.account_number if a else str(aid),
                "account_name": a.name if a else "",
                "account_label": label_for(a, db) if a else str(aid),
                "register_amount": float(reg_val),
                "gl_balance": float(gl_val),
                "variance": float(gl_val - reg_val),
                "gl_at_last_depr": float(gl_cutoff_val),
            }
        )

    total_cost = sum(r["cost"] for r in rows)
    total_accum = sum(r["accumulated_depreciation"] for r in rows)
    total_nbv = sum(r["book_value"] for r in rows)
    gl_nbv = float(gl_total_cost - gl_total_accum)

    return {
        "types": rows,
        "total_cost": total_cost,
        "total_accumulated": total_accum,
        "total_book_value": total_nbv,
        "gl_reconciliation": {
            "register_last_depreciation_date": (
                register_last_depr.isoformat() if register_last_depr else None
            ),
            "accounts": gl_accounts,
            "gl_total_cost": float(gl_total_cost),
            "gl_total_accumulated": float(gl_total_accum),
            "gl_total_book_value": gl_nbv,
            # in Decimal, so a difference of nothing reads as exactly zero
            "cost_variance": float(
                gl_total_cost - sum(cost_by_acct.values(), Decimal("0"))
            ),
            "accum_variance": float(
                gl_total_accum - sum(accum_by_acct.values(), Decimal("0"))
            ),
            "nbv_variance": float(
                (gl_total_cost - gl_total_accum)
                - (
                    sum(cost_by_acct.values(), Decimal("0"))
                    - sum(accum_by_acct.values(), Decimal("0"))
                )
            ),
        },
    }
