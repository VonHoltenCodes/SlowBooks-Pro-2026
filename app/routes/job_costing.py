# ============================================================================
# Job costing routes: cost types, equipment, Job Cost Entries (incl.
# allocations and void). Bookkeeper-writable like the rest of daily books.
# ============================================================================

from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload, object_session

from app.services.terminology import said
from app.database import get_db
from app.routes._helpers import reject_null_updates, refuse_unknown_filters
from app.models.accounts import Account, AccountType
from app.models.cost_codes import CostCode
from app.models.job_costing import CostType, Equipment, JobCost, JobCostLine
from app.models.jobs import Job
from app.schemas.common import whole_cents
from app.schemas.job_costing import (
    AllocationCreate,
    AllocationPreview,
    CostTypeCreate,
    CostTypeResponse,
    CostTypeUpdate,
    EquipmentCreate,
    EquipmentResponse,
    EquipmentUpdate,
    JobCostCreate,
    JobCostLineResponse,
    JobCostResponse,
    JobCostReversesOn,
)
from app.services import accrued_job_costs, labor_text, system_accounts
from app.services.journal_controls import JOB_COST, refuse_control_line
from app.services.closing_date import check_closing_date
from app.services.job_costing import (
    OFFSET_ACCOUNTS,
    allocate_cost,
    allocation_preview,
    cost_type_map,
    ensure_default_cost_types,
    next_job_cost_number,
    post_job_cost,
    resolve_line_accounts,
    void_job_cost,
)

# ── Cost types ───────────────────────────────────────────────────────────

cost_types_router = APIRouter(prefix="/api/cost-types", tags=["cost-types"])


def _ct_response(row: CostType) -> CostTypeResponse:
    data = CostTypeResponse.model_validate(row)
    data.default_account_name = (
        row.default_account.name if row.default_account else None
    )
    data.offset_account_name = row.offset_account.name if row.offset_account else None
    data.burden_offset_account_name = (
        row.burden_offset_account.name if row.burden_offset_account else None
    )
    return data


def _account_or_404(db: Session, account_id: Optional[int]):
    if account_id is not None and not db.get(Account, account_id):
        raise HTTPException(status_code=404, detail="Account not found")


@cost_types_router.get("", response_model=list[CostTypeResponse])
def list_cost_types(include_inactive: bool = False, db: Session = Depends(get_db)):
    # the company's own: the migration and the first write seed the five
    # starting types, a read never does (#662)
    q = db.query(CostType)
    if not include_inactive:
        q = q.filter(CostType.is_active.is_(True))
    return [
        _ct_response(r) for r in q.order_by(CostType.sort_order, CostType.code).all()
    ]


@cost_types_router.post("", response_model=CostTypeResponse, status_code=201)
def create_cost_type(data: CostTypeCreate, db: Session = Depends(get_db)):
    ensure_default_cost_types(db)
    if db.query(CostType).filter(CostType.code == data.code).first():
        raise HTTPException(
            status_code=409, detail=said("Cost type '{}' already exists", data.code)
        )
    for f in ("default_account_id", "offset_account_id", "burden_offset_account_id"):
        _account_or_404(db, getattr(data, f))
    row = CostType(**data.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return _ct_response(row)


@cost_types_router.put("/{type_id}", response_model=CostTypeResponse)
def update_cost_type(type_id: int, data: CostTypeUpdate, db: Session = Depends(get_db)):
    row = db.get(CostType, type_id)
    if not row:
        raise HTTPException(status_code=404, detail="Cost type not found")
    changes = reject_null_updates(CostType, data.model_dump(exclude_unset=True))
    for f in ("default_account_id", "offset_account_id", "burden_offset_account_id"):
        if f in changes:
            _account_or_404(db, changes[f])
    if changes.get("name") is not None and not changes["name"].strip():
        raise HTTPException(status_code=422, detail="Cost type name cannot be blank")
    for k, v in changes.items():
        setattr(row, k, v)
    db.commit()
    db.refresh(row)
    return _ct_response(row)


@cost_types_router.delete("/{type_id}")
def delete_cost_type(type_id: int, db: Session = Depends(get_db)):
    row = db.get(CostType, type_id)
    if not row:
        raise HTTPException(status_code=404, detail="Cost type not found")
    in_use = (
        db.query(CostCode.id).filter(CostCode.cost_type == row.code).first()
        or db.query(JobCostLine.id).filter(JobCostLine.cost_type == row.code).first()
    )
    if in_use or row.code in ("labor", "material", "subcontract", "equipment", "other"):
        raise HTTPException(
            status_code=400,
            detail="Cost type is in use or is a standard type — mark it inactive instead",
        )
    db.delete(row)
    db.commit()
    return {"message": "Cost type deleted"}


# Default cost (debit) account per cost type, by seed-chart number, so a
# stock company shows Materials / Labor / Subs on its P&L instead of one
# lump. Anything unmapped (or a chart without these) falls through to
# Cost of Goods Sold, then to a "Job Costs" COGS account created on demand.
_DEFAULT_COST_ACCOUNTS = {
    "material": "5100",  # Materials Cost
    "labor": "5200",  # Labor Cost
    "subcontract": "5300",  # Subcontractor Costs
}
_COGS_UMBRELLA = "5000"


def _default_cost_account(db: Session, ct: CostType, cache: dict) -> Account:
    """Seed-chart COGS account for the cost type, else the COGS umbrella,
    else one shared 'Job Costs' account (created once)."""
    for number in (_DEFAULT_COST_ACCOUNTS.get(ct.code), _COGS_UMBRELLA):
        if number:
            acct = db.query(Account).filter(Account.account_number == number).first()
            if acct and acct.account_type == AccountType.COGS:
                return acct
    if "job_cost" not in cache:
        # made once and remembered by id, so a rename keeps it (#1432)
        cache["job_cost"] = system_accounts.ensure(db, system_accounts.JOB_COSTS)
    return cache["job_cost"]


@cost_types_router.post("/setup-offsets", response_model=list[CostTypeResponse])
def setup_offset_accounts(db: Session = Depends(get_db)):
    """Create the applied-cost accounts (if missing) and point every cost
    type at them, so Job Cost Entries and time postings work out of the box.
    Existing choices on a cost type are left alone."""
    ensure_default_cost_types(db)
    # each made once (its suggested number kept only if the chart hasn't used
    # it) and remembered by id, so a renamed one stays the offset (#1432)
    found: dict[str, Account] = {
        key: system_accounts.ensure(db, key) for key, *_rest in OFFSET_ACCOUNTS
    }
    cache: dict = {}
    for ct in db.query(CostType).all():
        if not ct.default_account_id:
            ct.default_account_id = _default_cost_account(db, ct, cache).id
        if not ct.offset_account_id:
            if ct.is_labor:
                ct.offset_account_id = found["applied_labor"].id
            elif ct.code == "equipment":
                ct.offset_account_id = found["applied_equipment"].id
            else:
                ct.offset_account_id = found["applied_overhead"].id
        if ct.is_labor and not ct.burden_offset_account_id:
            ct.burden_offset_account_id = found["applied_burden"].id
    db.commit()
    return list_cost_types(include_inactive=False, db=db)


# ── Equipment ────────────────────────────────────────────────────────────

equipment_router = APIRouter(prefix="/api/equipment", tags=["equipment"])


def _eq_response(row: Equipment) -> EquipmentResponse:
    data = EquipmentResponse.model_validate(row)
    data.cost_code_label = row.cost_code.label if row.cost_code else None
    fa = row.fixed_asset
    data.fixed_asset_label = f"{fa.asset_number} {fa.name}" if fa else None
    return data


def _fixed_asset_or_404(db: Session, asset_id) -> None:
    """A unit's fixed asset (#1568) must be one on the books; at most one
    unit stands for it, so its depreciation is counted once."""
    if asset_id is None:
        return
    from app.models.fixed_assets import FixedAsset

    if db.get(FixedAsset, asset_id) is None:
        raise HTTPException(status_code=404, detail="Fixed asset not found")


def _refuse_a_second_unit_on(db: Session, asset_id, eq_id=None) -> None:
    if asset_id is None:
        return
    q = db.query(Equipment).filter(Equipment.fixed_asset_id == asset_id)
    if eq_id is not None:
        q = q.filter(Equipment.id != eq_id)
    other = q.first()
    if other:
        raise HTTPException(
            status_code=409,
            detail=f"That fixed asset is already {other.name}'s; a fixed asset "
            "stands for one unit, so its depreciation is counted once.",
        )


@equipment_router.get("", response_model=list[EquipmentResponse])
def list_equipment(include_inactive: bool = False, db: Session = Depends(get_db)):
    q = db.query(Equipment).options(joinedload(Equipment.cost_code))
    if not include_inactive:
        q = q.filter(Equipment.is_active.is_(True))
    return [_eq_response(r) for r in q.order_by(Equipment.name).all()]


@equipment_router.post("", response_model=EquipmentResponse, status_code=201)
def create_equipment(data: EquipmentCreate, db: Session = Depends(get_db)):
    _account_or_404(db, data.recovery_account_id)
    _fixed_asset_or_404(db, data.fixed_asset_id)
    _refuse_a_second_unit_on(db, data.fixed_asset_id)
    row = Equipment(**data.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return _eq_response(row)


@equipment_router.put("/{eq_id}", response_model=EquipmentResponse)
def update_equipment(eq_id: int, data: EquipmentUpdate, db: Session = Depends(get_db)):
    row = db.get(Equipment, eq_id)
    if not row:
        raise HTTPException(status_code=404, detail="Equipment not found")
    changes = reject_null_updates(Equipment, data.model_dump(exclude_unset=True))
    if "recovery_account_id" in changes:
        _account_or_404(db, changes["recovery_account_id"])
    if "fixed_asset_id" in changes:
        _fixed_asset_or_404(db, changes["fixed_asset_id"])
        _refuse_a_second_unit_on(db, changes["fixed_asset_id"], eq_id)
    for k, v in changes.items():
        setattr(row, k, v)
    db.commit()
    db.refresh(row)
    return _eq_response(row)


@equipment_router.delete("/{eq_id}")
def delete_equipment(eq_id: int, db: Session = Depends(get_db)):
    row = db.get(Equipment, eq_id)
    if not row:
        raise HTTPException(status_code=404, detail="Equipment not found")
    if db.query(JobCostLine.id).filter(JobCostLine.equipment_id == eq_id).first():
        raise HTTPException(
            status_code=400,
            detail="Equipment has posted job costs — mark it inactive instead",
        )
    # a bill line or journal line coded to the unit (#1568) keeps it too
    from app.models.bills import BillLine
    from app.models.transactions import TransactionLine

    coded = (
        db.query(BillLine.id).filter(BillLine.equipment_id == eq_id).first()
        or db.query(TransactionLine.id)
        .filter(TransactionLine.equipment_id == eq_id)
        .first()
    )
    if coded:
        raise HTTPException(
            status_code=400,
            detail="Equipment has bill lines coded to it — mark it inactive instead",
        )
    db.delete(row)
    db.commit()
    return {"message": "Equipment deleted"}


# ── Job Cost Entries ─────────────────────────────────────────────────────

job_costs_router = APIRouter(prefix="/api/job-costs", tags=["job-costs"])


def _withhold_pay(data: JobCostResponse, jc: JobCost) -> None:
    """The entry as a reader without payroll access is given it (2.34.1):
    a line that names an employee keeps its hours and amount and gives
    neither the rate nor who it is, so the two cannot be put together."""
    names = set()
    for lr, ln in zip(data.lines, jc.lines):
        if ln.employee_id is None:
            lr.description = labor_text.without_pay(lr.description)
            continue
        name = ln.employee.full_name if ln.employee else None
        names.add(name)
        lr.description = labor_text.without_name(lr.description, name)
        lr.rate = None
        lr.employee_id = None
        lr.time_entry_id = None
    data.memo = labor_text.without_pay(data.memo)
    for name in names:
        data.memo = labor_text.without_name(data.memo, name)


def _jc_response(jc: JobCost) -> JobCostResponse:
    data = JobCostResponse.model_validate(jc)
    data.job_name = jc.job.full_name if jc.job else None
    data.lines = []
    for ln in jc.lines:
        lr = JobCostLineResponse.model_validate(ln)
        lr.job_name = (
            ln.job.full_name if ln.job else (jc.job.full_name if jc.job else None)
        )
        lr.cost_code_label = ln.cost_code.label if ln.cost_code else None
        lr.debit_account_name = ln.debit_account.name if ln.debit_account else None
        lr.credit_account_name = ln.credit_account.name if ln.credit_account else None
        data.lines.append(lr)
    db = object_session(jc)
    if labor_text.withheld_from(db):
        _withhold_pay(data, jc)
    # an accrual (#897): what it put on 2010 and when it reverses
    if db is not None:
        data.accrued = accrued_job_costs.accrued_amount(
            jc, accrued_job_costs.account_id(db)
        )
    data.reversed_on = accrued_job_costs.reversal_date(jc)
    return data


def _jc_get(db: Session, jc_id: int) -> JobCost:
    jc = (
        db.query(JobCost)
        .options(joinedload(JobCost.job), joinedload(JobCost.lines))
        .filter(JobCost.id == jc_id)
        .first()
    )
    if not jc:
        from app.services.terminology import AsWritten, terms_from_db

        # sentence case on a nonprofit too: "Grant cost entry not found"
        raise HTTPException(
            status_code=404,
            detail=AsWritten(f"{terms_from_db(db)('Job')} cost entry not found"),
        )
    return jc


@job_costs_router.get("", response_model=list[JobCostResponse])
def list_job_costs(
    job_id: Optional[int] = None,
    status: Optional[str] = None,
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(JobCost).options(joinedload(JobCost.job), joinedload(JobCost.lines))
    if job_id is not None:
        q = q.filter(
            (JobCost.job_id == job_id)
            | JobCost.id.in_(
                db.query(JobCostLine.job_cost_id).filter(JobCostLine.job_id == job_id)
            )
        )
    if status:
        q = q.filter(JobCost.status == status)
    if start_date:
        q = q.filter(JobCost.date >= start_date)
    if end_date:
        q = q.filter(JobCost.date <= end_date)
    return [
        _jc_response(jc)
        for jc in q.order_by(JobCost.date.desc(), JobCost.id.desc()).all()
    ]


def _allocation_jobs(db: Session, job_ids: list[int]) -> list[int]:
    """The jobs an allocation spreads over: those named, else every active
    job; none at all is refused."""
    if not job_ids:
        job_ids = [j.id for j in db.query(Job).filter(Job.is_active.is_(True)).all()]
    if not job_ids:
        raise HTTPException(status_code=422, detail="No jobs to allocate to")
    return job_ids


def _weight_pairs(values: list[str], example: str) -> list[tuple[str, Decimal]]:
    """`key:number` pairs from a preview's query, such as 12:50."""
    out = []
    for raw in values:
        key, sep, num = str(raw).partition(":")
        try:
            if not sep or not key.strip():
                raise ValueError
            value = Decimal(num.strip())
            if not value.is_finite():
                raise ValueError
        except (ArithmeticError, ValueError):
            raise HTTPException(
                status_code=422,
                detail=said("{} is not a weight: write each as ", raw) + example + ".",
            )
        out.append((key.strip(), value))
    return out


@job_costs_router.get(
    "/allocation-preview",
    response_model=AllocationPreview,
    dependencies=[Depends(refuse_unknown_filters)],
)
def preview_allocation(
    amount: Decimal = Query(...),
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    job_ids: list[int] = Query(default=[]),
    weights: list[str] = Query(default=[]),
    type_weights: list[str] = Query(default=[]),
    leave_out_material: bool = False,
    db: Session = Depends(get_db),
):
    """What each job would get by each way of spreading `amount`, side by
    side, before anything posts (#1567). A read: anyone who can open the
    allocation screen can preview, and nothing is written."""
    try:
        whole_cents("An amount to allocate")(amount)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    explicit = {}
    for key, w in _weight_pairs(weights, "job id:weight, such as 12:50"):
        if not key.isdigit():
            raise HTTPException(
                status_code=422, detail=said("{} is not a job id.", key)
            )
        explicit[int(key)] = w
    # the jobs named, else those given a weight, else every active job
    job_ids = _allocation_jobs(db, job_ids or list(explicit))
    # Weights below: a job given none weighs 1, as on the allocation form
    explicit = {j: explicit.get(j, Decimal("1")) for j in job_ids}
    type_percents = dict(
        _weight_pairs(type_weights, "cost type:percent, such as material:35")
    )
    try:
        return allocation_preview(
            db,
            amount=amount,
            job_ids=job_ids,
            start_date=start_date,
            end_date=end_date,
            explicit=explicit,
            type_percents=type_percents,
            leave_out_material=leave_out_material,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@job_costs_router.get("/{jc_id}", response_model=JobCostResponse)
def get_job_cost(jc_id: int, db: Session = Depends(get_db)):
    return _jc_response(_jc_get(db, jc_id))


@job_costs_router.post("", response_model=JobCostResponse, status_code=201)
def create_job_cost(data: JobCostCreate, db: Session = Depends(get_db)):
    check_closing_date(db, data.date)
    if data.job_id is not None and not db.get(Job, data.job_id):
        raise HTTPException(status_code=404, detail="Job not found")
    types = cost_type_map(db)
    jc = JobCost(
        number=next_job_cost_number(db),
        date=data.date,
        job_id=data.job_id,
        memo=data.memo,
        source="manual",
    )
    db.add(jc)
    db.flush()
    for i, ln in enumerate(data.lines):
        if not (ln.job_id or data.job_id):
            raise HTTPException(status_code=422, detail=f"Line {i + 1}: pick a job")
        if ln.job_id and not db.get(Job, ln.job_id):
            raise HTTPException(status_code=404, detail=f"Line {i + 1}: job not found")
        code = db.get(CostCode, ln.cost_code_id) if ln.cost_code_id else None
        if ln.cost_code_id and not code:
            raise HTTPException(
                status_code=404, detail=f"Line {i + 1}: cost code not found"
            )
        equipment = db.get(Equipment, ln.equipment_id) if ln.equipment_id else None
        ctype = (
            ln.cost_type
            or (code.cost_type if code else None)
            or ("equipment" if equipment else "other")
        )
        if ctype not in types:
            raise HTTPException(
                status_code=422,
                detail=said("Line {}: unknown cost type '{}'", i + 1, ctype),
            )
        credit_account_id = ln.credit_account_id
        if ln.accrue:
            # the offset is 2010 Accrued Job Costs, made on first use (#897)
            credit_account_id = accrued_job_costs.ensure_account(db)
        try:
            debit, credit = resolve_line_accounts(
                db,
                types,
                code,
                ctype,
                ln.debit_account_id,
                credit_account_id,
                is_burden=ln.is_burden,
                equipment=equipment,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Line {i + 1}: {exc}")
        # A/P holds bills, A/R invoices: neither takes a job cost line (#897)
        for acct_id in (debit, credit):
            refuse_control_line(db, db.get(Account, acct_id), i + 1, JOB_COST)
        rate = ln.rate
        if equipment and (rate is None or rate == 0):
            rate = Decimal(str(equipment.hourly_rate))
        # The schema pre-computes amount = qty × rate; when the rate came from
        # the equipment list that pre-computation was 0, so redo it here.
        amount = ln.amount
        if amount is None or (amount == 0 and rate and ln.quantity):
            amount = (Decimal(str(ln.quantity)) * Decimal(str(rate))).quantize(
                Decimal("0.01")
            )
        jc.lines.append(
            JobCostLine(
                job_cost_id=jc.id,
                job_id=ln.job_id,
                cost_code_id=(
                    code.id if code else (equipment.cost_code_id if equipment else None)
                ),
                cost_type=ctype,
                description=ln.description,
                quantity=ln.quantity,
                rate=rate,
                amount=amount,
                debit_account_id=debit,
                credit_account_id=credit,
                employee_id=ln.employee_id,
                equipment_id=ln.equipment_id,
                is_burden=ln.is_burden,
                is_billable=ln.is_billable,
                line_order=i,
            )
        )
    db.flush()
    try:
        post_job_cost(db, jc)
        accrued_job_costs.settle_reverses_on(
            db, jc, "reverses_on" in data.model_fields_set, data.reverses_on
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    db.commit()
    return _jc_response(_jc_get(db, jc.id))


@job_costs_router.post("/allocate", response_model=JobCostResponse, status_code=201)
def allocate(data: AllocationCreate, db: Session = Depends(get_db)):
    check_closing_date(db, data.date)
    job_ids = _allocation_jobs(db, [t.job_id for t in data.targets])
    explicit = (
        {t.job_id: t.weight for t in data.targets} if data.method == "percent" else None
    )
    credit_account_id = data.credit_account_id
    if data.accrue:
        credit_account_id = accrued_job_costs.ensure_account(db)
    try:
        jc = allocate_cost(
            db,
            txn_date=data.date,
            amount=data.amount,
            method=data.method,
            job_ids=job_ids,
            cost_code_id=data.cost_code_id,
            cost_type=data.cost_type,
            debit_account_id=data.debit_account_id,
            credit_account_id=credit_account_id,
            memo=data.memo,
            start_date=data.start_date,
            end_date=data.end_date,
            explicit=explicit,
            refuse_controls=True,
            type_percents=data.type_weights,
            leave_out_material=data.leave_out_material,
        )
        accrued_job_costs.settle_reverses_on(
            db, jc, "reverses_on" in data.model_fields_set, data.reverses_on
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    db.commit()
    return _jc_response(_jc_get(db, jc.id))


@job_costs_router.put("/{jc_id}/reverses-on", response_model=JobCostResponse)
def set_reverses_on(jc_id: int, data: JobCostReversesOn, db: Session = Depends(get_db)):
    """Move or clear an accrual's Reverses on date (#897) before it reverses.
    Null leaves the accrual open until a date is set again."""
    jc = _jc_get(db, jc_id)
    if jc.status == "void":
        raise HTTPException(
            status_code=409, detail=f"{jc.number} is void; it does not reverse."
        )
    if not accrued_job_costs.is_accrual(db, jc):
        raise HTTPException(
            status_code=422,
            detail=said("{} credits nothing to ", jc.number)
            + accrued_job_costs.account_words(db)
            + ", so it has no reversal date.",
        )
    if jc.reversal_transaction_id:
        raise HTTPException(
            status_code=409,
            detail=f"{jc.number} already reversed on "
            f"{accrued_job_costs.reversal_date(jc).isoformat()}. Void the entry "
            "and enter it again to change it.",
        )
    if data.reverses_on is not None:
        check_closing_date(db, data.reverses_on)
    try:
        accrued_job_costs.check_reverses_on(jc, data.reverses_on)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    jc.reverses_on = data.reverses_on
    db.commit()
    return _jc_response(_jc_get(db, jc.id))


@job_costs_router.post("/{jc_id}/void", response_model=JobCostResponse)
def void(jc_id: int, db: Session = Depends(get_db)):
    jc = _jc_get(db, jc_id)
    if jc.source == "material_slip":
        # The slip moved stock as well; its own void puts both back.
        raise HTTPException(
            status_code=409,
            detail=f"{jc.memo or 'A material slip'} posted this entry. Void the "
            "slip on the job's Field tickets tab, which puts the stock back too.",
        )
    check_closing_date(db, jc.date)
    try:
        void_job_cost(db, jc)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    db.commit()
    return _jc_response(_jc_get(db, jc.id))
