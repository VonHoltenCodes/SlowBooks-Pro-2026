# ============================================================================
# Cost categories (#1206): the short list a company groups, marks up and
# posts its pass-through costs by, kept under Settings. Writes are an
# administrator's (_ADMIN_WRITE_PREFIXES in app/main.py), as the settings
# are: a category decides which accounts an invoice posts to.
# ============================================================================

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.accounts import Account, AccountType
from app.models.cost_categories import POST_INCOME_ACCOUNT, CostCategory
from app.routes._helpers import get_or_404, reject_null_updates
from app.schemas.cost_categories import (
    CostCategoryCreate,
    CostCategoryResponse,
    CostCategoryUpdate,
)
from app.services import cost_categories
from app.services.terminology import said

router = APIRouter(prefix="/api/cost-categories", tags=["cost-categories"])


def _response(db: Session, row: CostCategory) -> CostCategoryResponse:
    resp = CostCategoryResponse.model_validate(row)
    resp.markup_account_name = row.markup_account.name if row.markup_account else None
    resp.income_account_name = row.income_account.name if row.income_account else None
    resp.in_use = cost_categories.in_use(db, row)
    return resp


def _refuse_name(db: Session, name: str, except_id: Optional[int] = None) -> None:
    """One heading, one category: capitals aside, compared in Python so an
    accented letter folds on every database."""
    for other_id, other in db.query(CostCategory.id, CostCategory.name):
        if other_id != except_id and other.casefold() == name.casefold():
            raise HTTPException(
                status_code=409,
                detail=said("There is already a cost category named {}.", other),
            )


def _check_account(db: Session, account_id: Optional[int], what: str) -> None:
    if account_id is None:
        return
    account = db.get(Account, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if account.account_type != AccountType.INCOME or account.is_active is False:
        raise HTTPException(
            status_code=400,
            detail=said("{} is not an active income account. ", account.name)
            + f"Choose one for the {what}.",
        )


def _check_posting(posting: str, income_account_id: Optional[int]) -> None:
    if posting == POST_INCOME_ACCOUNT and income_account_id is None:
        raise HTTPException(
            status_code=400,
            detail="Choose the income account this category's costs post to.",
        )


@router.get("", response_model=list[CostCategoryResponse])
def list_cost_categories(include_inactive: bool = False, db: Session = Depends(get_db)):
    """The categories in use, in their order; `include_inactive` lists the
    others too."""
    q = db.query(CostCategory)
    if not include_inactive:
        q = q.filter(CostCategory.is_active.is_(True))
    rows = q.order_by(CostCategory.sort_order, CostCategory.name, CostCategory.id)
    return [_response(db, row) for row in rows]


@router.post("", response_model=CostCategoryResponse, status_code=201)
def create_cost_category(data: CostCategoryCreate, db: Session = Depends(get_db)):
    _refuse_name(db, data.name)
    _check_account(db, data.markup_account_id, "markup")
    _check_account(db, data.income_account_id, "costs")
    _check_posting(data.posting, data.income_account_id)
    fields = data.model_dump()
    if fields["sort_order"] is None:
        last = db.query(func.max(CostCategory.sort_order)).scalar() or 0
        fields["sort_order"] = min(last + 1, 9999)
    row = CostCategory(**fields)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _response(db, row)


@router.put("/{category_id}", response_model=CostCategoryResponse)
def update_cost_category(
    category_id: int, data: CostCategoryUpdate, db: Session = Depends(get_db)
):
    """Change a category. Invoices already saved keep the heading and the
    accounts they were saved with, until their lines are saved again."""
    row = get_or_404(db, CostCategory, category_id, "Cost category")
    changes = reject_null_updates(CostCategory, data.model_dump(exclude_unset=True))
    if "name" in changes:
        _refuse_name(db, changes["name"], except_id=row.id)
    for field, what in (
        ("markup_account_id", "markup"),
        ("income_account_id", "costs"),
    ):
        if field in changes and changes[field] != getattr(row, field):
            _check_account(db, changes[field], what)
    _check_posting(
        changes.get("posting", row.posting),
        changes.get("income_account_id", row.income_account_id),
    )
    for key, value in changes.items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return _response(db, row)


@router.delete("/{category_id}")
def delete_cost_category(category_id: int, db: Session = Depends(get_db)):
    row = get_or_404(db, CostCategory, category_id, "Cost category")
    if cost_categories.in_use(db, row):
        raise HTTPException(
            status_code=409,
            detail=said(
                "{} is on an invoice, an item or an account. Make it inactive "
                "instead.",
                row.name,
            ),
        )
    db.delete(row)
    db.commit()
    return {"message": "Cost category deleted"}
