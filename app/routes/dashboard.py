# ============================================================================
# Dashboard — the customizable overview.
#
#   GET /api/dashboard/widgets          catalog + the default layout
#   GET /api/dashboard/data?ids=a,b,c   data for those cards, keyed by id
#   GET /api/dashboard/weekly-revenue   a month's revenue by week
#
# Which cards a user sees and in what order is a per-user preference
# (/api/preferences/dashboard); the builders live in
# app/services/dashboard_widgets.py.
# ============================================================================

import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.dashboard_widgets import (
    WIDGETS,
    build,
    catalog,
    default_layout,
    weekly_revenue,
)
from app.services.fiscal_year import fiscal_calendar
from app.services.terminology import terms_from_db

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/widgets")
def list_widgets(db: Session = Depends(get_db)):
    t = terms_from_db(db)
    return {
        "widgets": catalog(t, fiscal_calendar(db)),
        "default_order": default_layout(t),
    }


@router.get("/data")
def widget_data(
    request: Request, ids: str = Query(default=""), db: Session = Depends(get_db)
):
    """Data for the requested widget ids (comma-separated). Unknown ids are
    ignored; no ids means the default layout."""
    t = terms_from_db(db)
    wanted = [w.strip() for w in ids.split(",") if w.strip()] or default_layout(t)
    offered = {w["id"] for w in catalog(t)}
    wanted = [w for w in wanted if w in WIDGETS and w in offered]
    if "receipts_review" in wanted:
        from app.services.receipt_queue import owner

        db.info["scan_owner"] = owner(request)
    return build(db, wanted)


@router.get("/weekly-revenue")
def weekly_revenue_data(
    month: str | None = Query(default=None, description="YYYY-MM; default this month"),
    db: Session = Depends(get_db),
):
    """The Weekly Revenue card's figures for any month: its Sunday-to-Saturday
    weeks, clipped to the month, each with the month's own revenue reading."""
    if month is None:
        return weekly_revenue(db)
    m = re.fullmatch(r"(\d{4})-(\d{2})", month)
    if not m or int(m.group(1)) < 1 or not 1 <= int(m.group(2)) <= 12:
        raise HTTPException(status_code=422, detail="Month must be written YYYY-MM")
    return weekly_revenue(db, int(m.group(1)), int(m.group(2)))
