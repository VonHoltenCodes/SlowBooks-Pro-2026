# ============================================================================
# Pending Change Order Log (#1570) — scope priced but not yet approved, per
# job and across jobs.
#
# The app's own record for it already exists: a potential change order (and
# an owner change order still in draft or pending) is priced and approves
# nothing. So the log reads change_orders, not a table of its own: every PCO
# (its latest revision) and every owner change order, with who it was sent
# to and when, its status today, its cost estimate and proposed price, and
# the change order a promoted PCO became. Sub change orders move a
# commitment, not the owner's contract, and stay off it.
#
# Open (draft or pending) rows are EXPOSURE: they post nothing, and the
# contract and budget move only when an owner change order is approved. The
# job's line on the log (count, price, contract if all approved) is the same
# figure the job's screens show (change_orders.pending_exposure).
# ============================================================================

from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.models.change_orders import CO_OPEN_KINDS, CO_OPEN_STATUSES, ChangeOrder
from app.services.accounting import _q
from app.services.change_orders import co_totals, exposure_of

_ZERO = Decimal("0")

# The status filter: "open" (draft or pending, the default) is what is still
# out with the owner; "all" is every row; the rest name one status.
LOG_STATUSES = (
    "open",
    "draft",
    "pending",
    "promoted",
    "approved",
    "rejected",
    "withdrawn",
    "void",
    "all",
)

STATUS_WORDS = {
    "draft": "Draft",
    "pending": "Pending",
    "promoted": "Promoted",
    "approved": "Approved",
    "rejected": "Rejected",
    "withdrawn": "Withdrawn",
    "void": "Void",
}

KIND_WORDS = {"pco": "Potential", "owner": "Owner"}

PENDING_CO_COLUMNS = [
    {"key": "number", "label": "Number", "kind": "text"},
    {"key": "date", "label": "Date", "kind": "text"},
    {"key": "kind_label", "label": "Kind", "kind": "text"},
    {"key": "title", "label": "Title", "kind": "text"},
    {"key": "sent_to", "label": "Sent to", "kind": "text"},
    {"key": "sent_on", "label": "Sent on", "kind": "text"},
    {"key": "status_label", "label": "Status", "kind": "text"},
    {"key": "linked", "label": "Change order", "kind": "text"},
    {"key": "notes", "label": "Notes", "kind": "text"},
    {"key": "cost", "label": "Cost estimate", "kind": "money"},
    {"key": "price", "label": "Proposed", "kind": "money"},
]

# The CSV carries the description and funding too (the screen and the PDF
# keep to the columns above).
PENDING_CO_EXPORT_EXTRA = [
    {"key": "description", "label": "Description", "kind": "text"},
    {"key": "funding", "label": "Funding", "kind": "text"},
]


def _day_of(co: ChangeOrder) -> Optional[date]:
    """The day a change order is on the log: its own date, else the day it
    was made."""
    if co.date is not None:
        return co.date
    if co.created_at is not None:
        from app.services.job_reports import _local_date

        return _local_date(co.created_at)
    return None


def _wanted(co: ChangeOrder, log_status: str) -> bool:
    if log_status == "all":
        return True
    if log_status == "open":
        return co.status in CO_OPEN_STATUSES
    return co.status == log_status


def pending_change_order_log(
    db: Session,
    as_of: Optional[date] = None,
    job_id: Optional[int] = None,
    customer_id: Optional[int] = None,
    status: Optional[str] = None,
    include_closed: bool = False,
    log_status: str = "open",
) -> dict:
    """The log: per job, the potential and owner change orders dated on or
    before `as_of` (default today) whose status today matches `log_status`,
    each with its figures, and the job's open count, cost and price with the
    contract if all were approved (every open one on the date, whatever the
    filter shows). Jobs with no row are left out. Totals are the open
    figures across the jobs shown and the rows shown counted by status."""
    from app.services.job_reports import _customer_name, select_jobs

    as_of = as_of or date.today()
    jobs = select_jobs(db, job_id, customer_id, status, include_closed, as_of)
    by_job = {j.id: j for j in jobs}
    cos = (
        db.query(ChangeOrder)
        .filter(
            ChangeOrder.job_id.in_(list(by_job)),
            ChangeOrder.kind.in_(CO_OPEN_KINDS),
            ChangeOrder.status != "superseded",
        )
        .order_by(ChangeOrder.number)
        .all()
        if by_job
        else []
    )
    numbers = {co.id: co.number for co in cos}
    statuses = {co.id: co.status for co in cos}
    # an owner CO's source PCOs (several roll into one)
    sources: dict[int, list[str]] = {}
    for co in cos:
        if co.promoted_to_id is not None:
            sources.setdefault(co.promoted_to_id, []).append(co.number)

    per_job: dict[int, list[ChangeOrder]] = {}
    open_by_job: dict[int, list[ChangeOrder]] = {}
    for co in cos:
        day = _day_of(co)
        if day is not None and day > as_of:
            continue
        if _wanted(co, log_status):
            per_job.setdefault(co.job_id, []).append(co)
        if co.status in CO_OPEN_STATUSES:
            open_by_job.setdefault(co.job_id, []).append(co)

    out_jobs = []
    counts: dict[str, int] = {}
    for job in jobs:
        rows_cos = per_job.get(job.id)
        if not rows_cos:
            continue
        rows = []
        for co in rows_cos:
            t = co_totals(co, job)
            counts[co.status] = counts.get(co.status, 0) + 1
            if co.kind == "pco" and co.promoted_to_id is not None:
                became = numbers.get(co.promoted_to_id)
                if became is None:
                    target = db.get(ChangeOrder, co.promoted_to_id)
                    became = target.number if target else ""
                    st = target.status if target else ""
                else:
                    st = statuses.get(co.promoted_to_id, "")
                linked = f"{became} ({STATUS_WORDS.get(st, st).lower()})"
            elif co.kind == "owner" and sources.get(co.id):
                linked = "from " + ", ".join(sources[co.id])
            else:
                linked = ""
            day = _day_of(co)
            rows.append(
                {
                    "id": co.id,
                    "number": co.number,
                    "date": day.isoformat() if day else None,
                    "kind": co.kind,
                    "kind_label": KIND_WORDS.get(co.kind, co.kind),
                    "title": co.title or "",
                    "description": co.description or "",
                    "funding": co.funding,
                    "sent_to": co.sent_to or "",
                    "sent_on": co.sent_on.isoformat() if co.sent_on else "",
                    "status": co.status,
                    "status_label": STATUS_WORDS.get(co.status, co.status),
                    "is_open": co.status in CO_OPEN_STATUSES,
                    "promoted_to_id": co.promoted_to_id,
                    "linked": linked,
                    "notes": co.notes or "",
                    "cost": float(t["cost_total"]),
                    "price": float(t["sell_total"]),
                    "lines": [
                        {
                            "cost_code": ln.cost_code.label if ln.cost_code else "",
                            "cost_type": ln.cost_type,
                            "description": ln.description or "",
                            "cost": float(_q(ln.amount)),
                            "price": float(_q(ln.sell_amount)),
                        }
                        for ln in co.lines
                    ],
                }
            )
        # the job's pending figures are all its open rows on the date,
        # whatever the status filter shows
        figs = exposure_of(open_by_job.get(job.id, []), job)
        contract = job.contract_amount
        if_approved = (
            _q(Decimal(str(contract)) + figs["contract_price"])
            if contract is not None
            else None
        )
        out_jobs.append(
            {
                "job_id": job.id,
                "job_name": job.name,
                "customer_id": job.customer_id,
                "customer_name": _customer_name(job),
                "rows": rows,
                "pending": {
                    "count": figs["count"],
                    "cost": float(figs["cost"]),
                    "price": float(figs["price"]),
                    "contract_price": float(figs["contract_price"]),
                    "contract": float(_q(contract)) if contract is not None else None,
                    "contract_if_all_approved": (
                        float(if_approved) if if_approved is not None else None
                    ),
                },
            }
        )
    total_count = sum(j["pending"]["count"] for j in out_jobs)
    total_cost = sum((Decimal(str(j["pending"]["cost"])) for j in out_jobs), _ZERO)
    total_price = sum((Decimal(str(j["pending"]["price"])) for j in out_jobs), _ZERO)
    return {
        "as_of": as_of.isoformat(),
        "log_status": log_status,
        "jobs": out_jobs,
        "totals": {
            "pending_count": total_count,
            "pending_cost": float(_q(total_cost)),
            "pending_price": float(_q(total_price)),
            "counts": counts,
        },
        "columns": PENDING_CO_COLUMNS,
        "export_columns": PENDING_CO_COLUMNS + PENDING_CO_EXPORT_EXTRA,
    }
