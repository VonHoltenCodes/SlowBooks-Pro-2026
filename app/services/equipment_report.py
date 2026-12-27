"""Equipment Earnings and Cost (#1568): what each piece of equipment earned
from jobs against what it cost, over a date range.

Per unit:

- Hours: the quantity of the posted Job Cost Entry lines that name the unit,
  dated in the range (the hours charged to jobs).
- Earned: the amount of those same lines, the charge-out each job was
  charged at the unit's rate. Each line posts a debit to the job and a
  credit of the same amount to the unit's recovery account, so Earned is
  what the recovery account was credited for this unit.
- Costs: the journal lines coded to the unit (a bill line's equipment, which
  rides to the line it posts) on an expense or cost of goods account, dated
  in the range, debits less credits. A voided bill's reversal carries the
  unit too, so a void nets to nothing.
- Depreciation: the expense lines of the depreciation entries posted for
  the fixed asset the unit is linked to, dated in the range.
- Total cost = Costs + Depreciation; Net = Earned - Total cost;
  Cost per hour = Total cost / Hours (blank with no hours).

The ledger is read on the accrual basis, as the stored balances are.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.accounts import Account, AccountType
from app.models.job_costing import Equipment, JobCost, JobCostLine
from app.models.transactions import Transaction, TransactionLine
from app.services.account_label import label_for
from app.services.bank_register import source_link, source_word

ZERO = Decimal("0")
CENT = Decimal("0.01")
_COST_TYPES = (AccountType.EXPENSE, AccountType.COGS)

EQUIPMENT_COLUMNS = [
    {"key": "code", "label": "Code", "kind": "text"},
    {"key": "name", "label": "Equipment", "kind": "text"},
    {"key": "hourly_rate", "label": "Rate", "kind": "money"},
    {"key": "hours", "label": "Hours", "kind": "num"},
    {"key": "earned", "label": "Earned", "kind": "money"},
    {"key": "costs", "label": "Costs", "kind": "money"},
    {"key": "depreciation", "label": "Depreciation", "kind": "money"},
    {"key": "total_cost", "label": "Total cost", "kind": "money"},
    {"key": "cost_per_hour", "label": "Cost per hour", "kind": "money"},
    {"key": "net", "label": "Net", "kind": "money"},
]

DETAIL_COLUMNS = [
    {"key": "date", "label": "Date", "kind": "text"},
    {"key": "kind", "label": "Type", "kind": "text"},
    {"key": "reference", "label": "Number", "kind": "text"},
    {"key": "name", "label": "Job / vendor", "kind": "text"},
    {"key": "account", "label": "Account", "kind": "text"},
    {"key": "description", "label": "Description", "kind": "text"},
    {"key": "hours", "label": "Hours", "kind": "num"},
    {"key": "earned", "label": "Earned", "kind": "money"},
    {"key": "cost", "label": "Cost", "kind": "money"},
]


def _d(v) -> Decimal:
    return Decimal(str(v or 0))


def _q(v: Decimal) -> Decimal:
    return v.quantize(CENT)


def _units(db: Session, equipment_id):
    q = db.query(Equipment)
    if equipment_id is not None:
        q = q.filter(Equipment.id == equipment_id)
    units = q.order_by(Equipment.name, Equipment.id).all()
    if equipment_id is not None and not units:
        raise HTTPException(status_code=404, detail="Equipment not found")
    return units


def _earned_lines(db: Session, ids, start: date, end: date):
    return (
        db.query(JobCostLine, JobCost)
        .join(JobCost, JobCost.id == JobCostLine.job_cost_id)
        .filter(
            JobCostLine.equipment_id.in_(ids),
            JobCost.status == "posted",
            JobCost.date >= start,
            JobCost.date <= end,
        )
        .order_by(JobCost.date, JobCost.id, JobCostLine.line_order, JobCostLine.id)
        .all()
    )


def _cost_lines(db: Session, ids, start: date, end: date):
    return (
        db.query(TransactionLine, Transaction, Account)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .join(Account, Account.id == TransactionLine.account_id)
        .filter(
            TransactionLine.equipment_id.in_(ids),
            Account.account_type.in_(_COST_TYPES),
            Transaction.date >= start,
            Transaction.date <= end,
        )
        .order_by(Transaction.date, Transaction.id, TransactionLine.id)
        .all()
    )


def _depreciation_lines(db: Session, asset_ids, start: date, end: date):
    if not asset_ids:
        return []
    return (
        db.query(TransactionLine, Transaction, Account)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .join(Account, Account.id == TransactionLine.account_id)
        .filter(
            Transaction.source_type == "depreciation",
            Transaction.source_id.in_(asset_ids),
            Account.account_type.in_(_COST_TYPES),
            Transaction.date >= start,
            Transaction.date <= end,
        )
        .order_by(Transaction.date, Transaction.id, TransactionLine.id)
        .all()
    )


def _check_range(start: date, end: date) -> None:
    if start > end:
        raise HTTPException(
            status_code=422, detail="The start date is after the end date."
        )


def _gather(db: Session, units, start: date, end: date):
    """Every line behind the figures, by unit id: earned (job cost lines),
    costs and depreciation (journal lines)."""
    ids = [u.id for u in units]
    by_asset = {u.fixed_asset_id: u.id for u in units if u.fixed_asset_id}
    earned = {i: [] for i in ids}
    costs = {i: [] for i in ids}
    dep = {i: [] for i in ids}
    if ids:
        for ln, jc in _earned_lines(db, ids, start, end):
            earned[ln.equipment_id].append((ln, jc))
        for ln, txn, acct in _cost_lines(db, ids, start, end):
            costs[ln.equipment_id].append((ln, txn, acct))
        for ln, txn, acct in _depreciation_lines(db, list(by_asset), start, end):
            dep[by_asset[txn.source_id]].append((ln, txn, acct))
    return earned, costs, dep


def _row(unit, earned, costs, dep) -> dict:
    hours = sum((_d(ln.quantity) for ln, _ in earned), ZERO)
    earned_amt = sum((_d(ln.amount) for ln, _ in earned), ZERO)
    cost_amt = sum((_d(ln.debit) - _d(ln.credit) for ln, _, _ in costs), ZERO)
    dep_amt = sum((_d(ln.debit) - _d(ln.credit) for ln, _, _ in dep), ZERO)
    total = cost_amt + dep_amt
    fa = unit.fixed_asset
    return {
        "equipment_id": unit.id,
        "code": unit.code or "",
        "name": unit.name,
        "is_active": bool(unit.is_active),
        "fixed_asset": f"{fa.asset_number} {fa.name}" if fa else None,
        "hourly_rate": _q(_d(unit.hourly_rate)),
        "hours": hours,
        "earned": _q(earned_amt),
        "costs": _q(cost_amt),
        "depreciation": _q(dep_amt),
        "total_cost": _q(total),
        "cost_per_hour": _q(total / hours) if hours else None,
        "net": _q(earned_amt - total),
    }


def equipment_report(
    db: Session,
    start: date,
    end: date,
    equipment_id: int | None = None,
    include_inactive: bool = False,
) -> dict:
    """One row per unit: hours charged to jobs, earned, costs, depreciation,
    total cost, cost per hour and net, with the totals. An inactive unit is
    listed when it has a figure in the range, or with include_inactive."""
    _check_range(start, end)
    units = _units(db, equipment_id)
    earned, costs, dep = _gather(db, units, start, end)
    rows = []
    for u in units:
        r = _row(u, earned[u.id], costs[u.id], dep[u.id])
        busy = earned[u.id] or costs[u.id] or dep[u.id]
        if u.is_active or busy or include_inactive or equipment_id is not None:
            rows.append(r)
    totals = {
        k: _q(sum((r[k] for r in rows), ZERO))
        for k in ("earned", "costs", "depreciation", "total_cost", "net")
    }
    totals["hours"] = sum((r["hours"] for r in rows), ZERO)
    totals["cost_per_hour"] = (
        _q(totals["total_cost"] / totals["hours"]) if totals["hours"] else None
    )
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "equipment_id": equipment_id,
        "columns": EQUIPMENT_COLUMNS,
        "rows": rows,
        "totals": totals,
    }


def _document(db: Session, txn: Transaction) -> tuple[str, str]:
    """A cost line's document number and name: a bill's number and vendor
    (its void's and edit's too), else the entry's reference and memo."""
    if txn.source_type in ("bill", "bill_void", "bill_edit") and txn.source_id:
        from app.models.bills import Bill

        bill = db.get(Bill, txn.source_id)
        if bill is not None:
            return bill.bill_number or "", bill.vendor.name if bill.vendor else ""
    return txn.reference or "", txn.description or ""


def equipment_detail(db: Session, equipment_id: int, start: date, end: date) -> dict:
    """The lines behind one unit's row: each Job Cost Entry line that
    charged it to a job (hours, earned), each journal line coded to it on a
    cost account, and each depreciation line of its fixed asset (cost),
    by date. The Earned, Hours and Cost columns add up to the unit's row."""
    _check_range(start, end)
    unit = _units(db, equipment_id)[0]
    earned, costs, dep = _gather(db, [unit], start, end)
    lines = []
    for ln, jc in earned[unit.id]:
        job = ln.job or jc.job
        lines.append(
            {
                "date": jc.date.isoformat(),
                "kind": "Job cost",
                "reference": jc.number,
                "name": job.full_name if job else "",
                "account": (
                    label_for(ln.credit_account, db) if ln.credit_account else ""
                ),
                "description": ln.description or jc.memo or "",
                "hours": _d(ln.quantity),
                "earned": _q(_d(ln.amount)),
                "cost": None,
                "link": f"#/job-costs/{jc.id}",
                "source": "earned",
            }
        )
    for source, found in (("cost", costs[unit.id]), ("depreciation", dep[unit.id])):
        for ln, txn, acct in found:
            reference, name = _document(db, txn)
            lines.append(
                {
                    "date": txn.date.isoformat(),
                    "kind": source_word(txn.source_type),
                    "reference": reference,
                    "name": name,
                    "account": label_for(acct, db),
                    "description": ln.description or "",
                    "hours": None,
                    "earned": None,
                    "cost": _q(_d(ln.debit) - _d(ln.credit)),
                    "link": (source_link(txn) or "").lstrip("/") or None,
                    "source": source,
                    "transaction_id": txn.id,
                }
            )
    lines.sort(key=lambda r: (r["date"], r["source"] != "earned"))
    row = _row(unit, earned[unit.id], costs[unit.id], dep[unit.id])
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "equipment": row,
        "columns": DETAIL_COLUMNS,
        "lines": lines,
    }
