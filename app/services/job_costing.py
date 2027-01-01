# ============================================================================
# Job costing services (Projects milestone 3).
#
# Cost types · cost-code tree · Job Cost Entry posting / void · time entries
# posted to jobs at a loaded rate with burden · allocations · budgets · the
# budget-vs-actual drill-down tree.
#
# Column vocabulary follows what contractors already read every week
# (Procore's standard budget view, QuickBooks Desktop's Estimates vs Actuals):
#   original  budget as entered / seeded from the estimate
#   changes   budget changes (change orders land here in a later milestone)
#   revised   original + changes
#   committed open purchase orders (sent / partial / received) not yet billed
#   actual    job-to-date posted cost
#   projected actual + committed (a contractor's also carries the budget no
#             commitment or cost has taken up yet, per code)
#   variance  revised - projected  (positive = under budget)
#   pct_used  projected / revised
# plus estimated vs actual revenue per code, QuickBooks style.
# ============================================================================

from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import func as sqlfunc
from sqlalchemy.orm import Session

from app.models.accounts import Account, AccountType
from app.models.cost_codes import CostCode
from app.services import imported_pay, labor_text
from app.services.account_tree import forms_cycle
from app.services.terminology import said, terms_from_db
from app.models.estimates import Estimate
from app.models.job_costing import (
    DEFAULT_COST_TYPES,
    CostType,
    Equipment,
    JobBudget,
    JobCost,
    JobCostLine,
)
from app.models.jobs import Job
from app.models.payroll import Employee, PayType
from app.models.purchase_orders import POStatus, PurchaseOrder, PurchaseOrderLine
from app.models.time_entries import TimeEntry, TimeEntryStatus, moves_costs
from app.models.transactions import Transaction, TransactionLine
from app.services.accounting import create_journal_entry, void_line_memo
from app.services.jobs_service import (
    doc_label_for,
    invoice_doc_labels,
    job_attribution,
    not_wip_entry,
)
from app.services.safe_errors import DataProblem

TWO = Decimal("0.01")


def _q(v) -> Decimal:
    return Decimal(str(v)).quantize(TWO, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# Cost types
# ---------------------------------------------------------------------------


def ensure_default_cost_types(db: Session) -> None:
    """Seed the five starting types on first use (fresh test databases and
    companies created before the migration converge on the same rows). For
    the write paths; a read takes read_cost_type_map, which never seeds
    (#662)."""
    existing = {r.code for r in db.query(CostType).all()}
    added = False
    for code, name, is_labor, order in DEFAULT_COST_TYPES:
        if code not in existing:
            db.add(CostType(code=code, name=name, is_labor=is_labor, sort_order=order))
            added = True
    if added:
        db.flush()


OFFSET_ACCOUNTS = (
    # (key, name, type, number) — the applied-cost pattern: job cost is debited,
    # the applied account is credited, and the real payroll / equipment /
    # overhead expense sits alongside it, so the company P&L is unchanged
    # while every job carries its share. Every offset must therefore be a
    # P&L (contra-expense) account: a balance-sheet offset would leave the
    # job cost on the P&L a second time once the real expense posts (the
    # pay run still debits Wages for the same hours). Each key is also its
    # role in system_accounts.py: made once, remembered by id (#1432).
    ("applied_labor", "Applied Labor Cost", AccountType.EXPENSE, "6900"),
    ("applied_burden", "Applied Labor Burden", AccountType.EXPENSE, "6910"),
    ("applied_equipment", "Applied Equipment Cost", AccountType.EXPENSE, "6920"),
    ("applied_overhead", "Applied Overhead", AccountType.EXPENSE, "6930"),
)

# A cost type's default account when the chart has no cost-of-goods account
# for it: one shared "Job Costs" account, made once (system_accounts.py).
JOB_COSTS_FALLBACK = ("Job Costs", AccountType.COGS, "5100")


# The job-cost account each starting cost type posts to when a line names
# none; construction setup fills the cost type's default account with it.
CONSTRUCTION_COST_TYPE_ACCOUNTS = (
    ("material", "5100", "Materials Cost"),
    ("labor", "5200", "Labor Cost"),
    ("subcontract", "5300", "Subcontractor Costs"),
    ("equipment", "5400", "Equipment Cost"),
    ("other", "5500", "Other Job Costs"),
)


def _cost_account_by_name(db: Session, number: str, name: str) -> Account | None:
    """The construction account `name` was made as (5400, 5500) under any
    name it was renamed to (#1432); a seeded one (5100-5300) by its name."""
    from app.services import system_accounts

    role = system_accounts.construction(number)
    if role in system_accounts.roles():
        return system_accounts.find(db, role)
    return db.query(Account).filter(Account.name == name).first()


def map_construction_cost_types(db: Session) -> None:
    """Point each starting cost type with no default account at its job-cost
    account: the COGS account with that number, else the account of that
    name. A type already mapped is left alone, and a chart with neither
    leaves the type unset. Flushes; the caller commits."""
    ensure_default_cost_types(db)
    types = {t.code: t for t in db.query(CostType).all()}
    for code, number, name in CONSTRUCTION_COST_TYPE_ACCOUNTS:
        ctype = types.get(code)
        if ctype is None or ctype.default_account_id:
            continue
        acct = (
            db.query(Account)
            .filter(
                Account.account_number == number,
                Account.account_type == AccountType.COGS,
            )
            .first()
        ) or _cost_account_by_name(db, number, name)
        if acct is not None:
            ctype.default_account_id = acct.id
    db.flush()


def job_cost_account_for(
    db: Session, cost_code_id: Optional[int], cost_type: Optional[str]
) -> Optional[int]:
    """The account a purchase line with a cost code or cost type and no
    account of its own posts to: the code's account, else the default
    account of the line's cost type (its own, else the code's). None when
    the line has neither, or neither names an account. A read: seeds
    nothing."""
    if not cost_code_id and not cost_type:
        return None
    code = db.get(CostCode, cost_code_id) if cost_code_id else None
    if code is not None and code.account_id:
        return code.account_id
    ctype_code = cost_type or (code.cost_type if code is not None else None)
    if not ctype_code:
        return None
    ctype = db.query(CostType).filter(CostType.code == ctype_code).first()
    return ctype.default_account_id if ctype is not None else None


def cost_type_map(db: Session) -> dict[str, CostType]:
    ensure_default_cost_types(db)
    return {r.code: r for r in db.query(CostType).all()}


def read_cost_type_map(db: Session) -> dict[str, CostType]:
    """The cost types by code, for a read: the company's own, or the five
    starting types unsaved while it has none (a read never seeds them,
    #662)."""
    rows = db.query(CostType).all() or [
        CostType(
            code=code,
            name=name,
            is_labor=is_labor,
            sort_order=order,
            burden_method="flat",
            is_active=True,
        )
        for code, name, is_labor, order in DEFAULT_COST_TYPES
    ]
    return {r.code: r for r in rows}


def account_cost_types(types: dict[str, CostType]) -> dict[int, str]:
    """{account id: cost type code} for each account exactly one cost type
    names as its default account (#1501). A job cost line with no cost type
    of its own and no cost code reads under that type in the job's cost
    reports; an account two or more types share names no type, so its lines
    stay under Other. A read: the line keeps no type of its own."""
    owners: dict[int, list[str]] = {}
    for t in types.values():
        if t.default_account_id:
            owners.setdefault(t.default_account_id, []).append(t.code)
    return {acct: codes[0] for acct, codes in owners.items() if len(codes) == 1}


def line_cost_type(
    db: Session, cost_code_id: Optional[int], cost_type: Optional[str]
) -> Optional[str]:
    """A document line's effective cost type (#550). A value given on the
    line is validated against the cost_types table, the same check the cost
    code gets; a blank falls back to the code's default so existing postings
    are unchanged. Raises HTTPException(422) on an unknown type."""
    if cost_type is not None:
        if cost_type not in cost_type_map(db):
            raise HTTPException(
                status_code=422,
                detail=said(
                    "Unknown cost type '{}' — add it under Settings → Cost Types",
                    cost_type,
                ),
            )
        return cost_type
    if cost_code_id:
        code = db.get(CostCode, cost_code_id)
        if code:
            return code.cost_type
    return None


def refuse_unknown_line_costs(db: Session, lines) -> None:
    """A sales line's cost code and cost type (#1055), checked before
    anything is written: a code that is not on the chart, or a type the
    cost_types table does not have, is refused with a 422 that names it.
    Lines without them pass, as every sales line did before."""
    for ln in lines:
        code_id = getattr(ln, "cost_code_id", None)
        if code_id is not None and db.get(CostCode, code_id) is None:
            raise HTTPException(
                status_code=422, detail=f"Cost code {code_id} was not found"
            )
        line_cost_type(db, code_id, getattr(ln, "cost_type", None))


NO_JOB_FOR_COSTS = (
    "A cost code or cost type says where a job's cost belongs, so it needs "
    "a job. Choose the job, or leave the cost code and cost type blank."
)


def job_line_costs(
    db: Session,
    cost_code_id: Optional[int],
    cost_type: Optional[str],
    job_id: Optional[int],
    label: str = "",
) -> dict:
    """The cost code and cost type a bank entry's line carries (#1501), as
    the journal line takes them: {"cost_code_id", "cost_type"}. Checked the
    way a bill line's are (refuse_unknown_line_costs, line_cost_type): a
    code that is not on the chart or a type the company does not have is
    refused, and a blank type is the code's own. They only mean something on
    a job, so either one on a line with no job is refused with a 422 that
    says so (`label` names the line: "Split line 2: "). Neither given: both
    None, and the job cost reports read the line by its account (#1501)."""
    if cost_code_id is None and cost_type is None:
        return {"cost_code_id": None, "cost_type": None}
    if job_id is None:
        raise HTTPException(status_code=422, detail=label + NO_JOB_FOR_COSTS)
    from types import SimpleNamespace

    refuse_unknown_line_costs(
        db, [SimpleNamespace(cost_code_id=cost_code_id, cost_type=cost_type)]
    )
    return {
        "cost_code_id": cost_code_id,
        "cost_type": line_cost_type(db, cost_code_id, cost_type),
    }


# ---------------------------------------------------------------------------
# Cost-code tree
# ---------------------------------------------------------------------------


def code_tree(codes: list[CostCode]) -> list[dict]:
    """Nest codes by parent_id. Orphans (parent inactive/missing) surface at
    the top so nothing disappears from a report."""
    by_id = {c.id: {"code": c, "children": []} for c in codes}
    roots = []
    for node in by_id.values():
        pid = node["code"].parent_id
        if pid and pid in by_id:
            by_id[pid]["children"].append(node)
        else:
            roots.append(node)

    def sort(nodes):
        nodes.sort(key=lambda n: (n["code"].code, n["code"].name))
        for n in nodes:
            sort(n["children"])

    sort(roots)
    return roots


def code_depth(db: Session, code: CostCode) -> int:
    depth, seen, cur = 0, set(), code
    while cur.parent_id and cur.parent_id not in seen:
        seen.add(cur.id)
        cur = db.get(CostCode, cur.parent_id)
        if not cur:
            break
        depth += 1
    return depth


def would_cycle(db: Session, code_id: int, new_parent_id: Optional[int]) -> bool:
    """A cost code can't become a child of its own descendant. Shares the
    chart's parent-loop walk (account_tree.forms_cycle), over CostCode."""
    return forms_cycle(db, CostCode, code_id, new_parent_id)


def import_cost_codes(db: Session, rows: list[dict]) -> dict:
    """Rows of {code, name, cost_type?, parent_code?, level?}. Codes are
    normalized to the "DD SS SS" division/section shape (a custom code is left
    as typed), the level is derived from the shape when a row doesn't give one,
    and a section with no parent_code is auto-parented to its division —
    created from the title table when the chart is missing it. Parents may
    appear after children; a second pass links them. Existing codes are updated
    (name / type / level / parent), never duplicated."""
    from app.services.cost_code_catalog import (
        code_level,
        division_of,
        ensure_division,
        normalize_code,
    )

    types = cost_type_map(db)
    created = updated = 0
    errors: list[str] = []
    by_code: dict[str, CostCode] = {c.code.lower(): c for c in db.query(CostCode).all()}

    def code_as_saved(raw: str) -> str:
        # A code that already exists as typed (case-insensitive) keeps its
        # stored form, so re-importing the same list is a no-op for every
        # chart; otherwise normalize to the division/section shape.
        raw = (raw or "").strip()
        hit = by_code.get(raw.lower())
        return (hit.code if hit else normalize_code(raw))[:20]

    for i, row in enumerate(rows, 1):
        code = code_as_saved(row.get("code"))
        name = (row.get("name") or "").strip()[:200]
        if not code or not name:
            errors.append(f"row {i}: code and name are required")
            continue
        ctype = (row.get("cost_type") or "other").strip().lower()
        if ctype not in types:
            errors.append(f"row {i}: unknown cost type '{ctype}'")
            continue
        # A level the row names wins; otherwise the shape derives one. A blank
        # neither-names-nor-derives leaves a pinned level alone on an update.
        derived = (row.get("level") or "").strip().lower() or code_level(code)
        existing = by_code.get(code.lower())
        if existing:
            existing.name, existing.cost_type = name, ctype
            if derived:
                existing.level = derived
            updated += 1
        else:
            existing = CostCode(code=code, name=name, cost_type=ctype, level=derived)
            db.add(existing)
            db.flush()
            by_code[code.lower()] = existing
            created += 1
    for i, row in enumerate(rows, 1):
        code = code_as_saved(row.get("code")).lower()
        parent_code = code_as_saved(row.get("parent_code")).lower()
        if not code or code not in by_code:
            continue
        child = by_code[code]
        if not parent_code:
            # No parent given: a section sits under its division.
            div = division_of(child.code)
            if div and div.lower() != code:
                before = len(by_code)
                parent = ensure_division(db, div, by_code)
                if len(by_code) > before:
                    created += 1
                child.parent_id = parent.id
            continue
        parent = by_code.get(parent_code)
        if not parent:
            errors.append(f"row {i}: parent '{parent_code}' not found")
            continue
        if parent.id == child.id or would_cycle(db, child.id, parent.id):
            errors.append(f"row {i}: parent would create a cycle")
            continue
        child.parent_id = parent.id
    db.flush()
    return {"created": created, "updated": updated, "errors": errors}


def parse_cost_code_csv(text: str) -> list[dict]:
    """'code,name,cost_type,parent_code' with or without a header line."""
    import csv
    import io

    rows = []
    reader = csv.reader(io.StringIO(text))
    for raw in reader:
        if not raw or not any(cell.strip() for cell in raw):
            continue
        cells = [c.strip() for c in raw] + ["", "", "", ""]
        if cells[0].lower() == "code" and cells[1].lower() == "name":
            continue
        rows.append(
            {
                "code": cells[0],
                "name": cells[1],
                "cost_type": cells[2] or "other",
                "parent_code": cells[3],
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Job Cost Entry
# ---------------------------------------------------------------------------


def next_job_cost_number(db: Session) -> str:
    last = (
        db.query(JobCost.number)
        .filter(JobCost.number.like("JC-%"))
        .order_by(JobCost.id.desc())
        .first()
    )
    n = 0
    if last:
        try:
            n = int(last[0].split("-")[1])
        except (IndexError, ValueError):
            n = db.query(sqlfunc.count(JobCost.id)).scalar() or 0
    return f"JC-{n + 1:06d}"


def resolve_line_accounts(
    db: Session,
    types: dict[str, CostType],
    cost_code: Optional[CostCode],
    cost_type: Optional[str],
    debit_account_id: Optional[int],
    credit_account_id: Optional[int],
    is_burden: bool = False,
    equipment: Optional[Equipment] = None,
) -> tuple[int, int]:
    """Debit = the given account, else the code's, else the type's default.
    Credit = the given account, else the equipment's recovery account, else
    the type's offset (burden offset for burden lines). Raises ValueError
    with the Settings fix when nothing resolves."""
    ctype = types.get(cost_type or (cost_code.cost_type if cost_code else "other"))
    debit = debit_account_id or (cost_code.account_id if cost_code else None)
    if not debit and ctype:
        debit = ctype.default_account_id
    if not debit:
        raise DataProblem(
            "No cost account for this line — pick one, or set a default account on "
            f"the '{ctype.name if ctype else cost_type}' cost type or the cost code in Settings"
        )
    credit = credit_account_id
    if not credit and equipment is not None:
        credit = equipment.recovery_account_id
    if not credit and ctype:
        credit = (
            ctype.burden_offset_account_id or ctype.offset_account_id
            if is_burden
            else ctype.offset_account_id
        )
    if not credit:
        raise DataProblem(
            "No offset account for this line — pick one, or set the offset account on "
            f"the '{ctype.name if ctype else cost_type}' cost type in Settings "
            "(Settings → Cost Types → Create default offset accounts)"
        )
    return int(debit), int(credit)


def post_job_cost(db: Session, jc: JobCost) -> Transaction:
    """One balanced entry: DR cost account per line (tagged to the line's
    job, code and type), CR the offset per line (untagged — the offset is
    company-side, so it lands in "No job" and the P&L still reconciles)."""
    lines: list[dict] = []
    job = jc.job
    total = Decimal("0")
    # the entry's own words in the company's vocabulary: a nonprofit's
    # register reads "Grant cost", a business's "Job cost"
    job_cost = terms_from_db(db).text("Job cost")
    for ln in jc.lines:
        amt = _q(ln.amount)
        if amt == 0:
            continue
        total += amt
        job_id = ln.job_id or jc.job_id
        desc = (
            ln.description or (ln.cost_code.label if ln.cost_code else "") or job_cost
        )
        lines.append(
            {
                "account_id": ln.debit_account_id,
                "debit": amt,
                "credit": Decimal("0"),
                "description": desc,
                "job_id": job_id,
                "cost_code_id": ln.cost_code_id,
                "cost_type": ln.cost_type,
                "is_billable": ln.is_billable,
            }
        )
        lines.append(
            {
                "account_id": ln.credit_account_id,
                "debit": Decimal("0"),
                "credit": amt,
                "description": f"Offset: {desc}",
                "job_id": None,
            }
        )
    if not lines:
        raise DataProblem("A job cost entry needs at least one line with an amount")
    label = job.full_name if job else "allocation"
    txn = create_journal_entry(
        db,
        jc.date,
        f"{job_cost} {jc.number} - {label}",
        lines,
        source_type="job_cost",
        source_id=jc.id,
        reference=jc.number,
    )
    jc.transaction_id = txn.id
    jc.total = total
    return txn


def void_job_cost(db: Session, jc: JobCost) -> None:
    if jc.status == "void":
        from app.services.terminology import AsWritten, terms_from_db

        # worded here, in sentence case ("Grant cost entry" on a nonprofit),
        # as its sibling refusals read; the boundary leaves it as it is
        raise DataProblem(
            AsWritten(f"{terms_from_db(db)('Job')} cost entry is already void")
        )
    txn = jc.transaction
    if txn is not None:
        reverse = [
            {
                "account_id": ln.account_id,
                "debit": ln.credit,
                "credit": ln.debit,
                "description": void_line_memo(ln.description),
                "job_id": ln.job_id,
                "cost_code_id": ln.cost_code_id,
                "cost_type": ln.cost_type,
            }
            for ln in txn.lines
        ]
        create_journal_entry(
            db,
            jc.date,
            f"VOID {txn.description or jc.number}",
            reverse,
            source_type="job_cost_void",
            source_id=jc.id,
            reference=jc.number,
        )
    if jc.reversal_transaction_id:
        # an accrual that already reversed (#897): its reversal goes too
        from app.services.accrued_job_costs import void_reversal

        void_reversal(db, jc)
    jc.status = "void"
    for te in db.query(TimeEntry).filter(TimeEntry.job_cost_id == jc.id).all():
        te.job_cost_id = None


# ---------------------------------------------------------------------------
# Time entries → job labor cost at a loaded rate, with burden
# ---------------------------------------------------------------------------

OT_MULT = Decimal("1.5")
DT_MULT = Decimal("2")
ANNUAL_HOURS = Decimal("2080")


def employee_cost_rate(emp: Employee) -> Decimal:
    if emp.cost_rate is not None and Decimal(str(emp.cost_rate)) > 0:
        return Decimal(str(emp.cost_rate))
    rate = Decimal(str(emp.pay_rate or 0))
    if emp.pay_type == PayType.SALARY:
        return (rate / ANNUAL_HOURS).quantize(Decimal("0.0001"))
    return rate


def labor_cost_for_entry(
    emp: Employee, entry: TimeEntry
) -> tuple[Decimal, Decimal, Decimal]:
    """(cost hours, rate, base cost). Overtime and double-time count at
    their pay multipliers so the job carries what the hours actually cost.

    Known simplification (Keith, #86 review): the burden % is then applied
    to this whole amount, premium included. Workers' comp premiums mostly
    exclude the overtime premium (FICA/FUTA don't), so a heavy-OT job
    carries slightly more burden than a class-by-class calculation would.
    Acceptable as a first cut; the payroll milestone (M4) replaces the flat
    % with the benefits engine's per-code rules."""
    rate = employee_cost_rate(emp)
    hours = (
        Decimal(str(entry.hours_regular or 0))
        + Decimal(str(entry.hours_overtime or 0)) * OT_MULT
        + Decimal(str(entry.hours_doubletime or 0)) * DT_MULT
    )
    return hours, rate, _q(hours * rate)


def post_time_entry_to_job(db: Session, entry: TimeEntry) -> JobCost:
    if entry.portal_entered and entry.status != TimeEntryStatus.APPROVED:
        raise DataProblem(
            "Approve the weekly timesheet before posting its time to a job"
        )
    if entry.job_cost_id:
        raise DataProblem("Time entry is already posted to its job")
    if not entry.job_id:
        raise DataProblem("Time entry has no job")
    if entry.status not in (TimeEntryStatus.APPROVED, TimeEntryStatus.SUBMITTED):
        raise DataProblem("Only submitted or approved time entries post to a job")
    emp = entry.employee or db.get(Employee, entry.employee_id)
    types = cost_type_map(db)
    labor = types.get("labor")
    code = db.get(CostCode, entry.cost_code_id) if entry.cost_code_id else None
    hours, rate, base = labor_cost_for_entry(emp, entry)
    if base <= 0:
        raise DataProblem("Time entry has no hours, or the employee has no cost rate")
    debit, credit = resolve_line_accounts(db, types, code, "labor", None, None)

    jc = JobCost(
        number=next_job_cost_number(db),
        date=entry.date,
        job_id=entry.job_id,
        memo=f"Labor — {emp.full_name} — {entry.date.isoformat()}",
        source="time_entry",
    )
    db.add(jc)
    db.flush()
    jc.lines.append(
        JobCostLine(
            job_cost_id=jc.id,
            cost_code_id=code.id if code else None,
            cost_type="labor",
            # the hours and not the rate (2.34.1): this text is copied to the
            # ledger memo and the audit log, which other roles read
            description=labor_text.hours_text(emp.full_name, hours),
            quantity=hours,
            rate=rate,
            amount=base,
            debit_account_id=debit,
            credit_account_id=credit,
            employee_id=emp.id,
            time_entry_id=entry.id,
            line_order=0,
        )
    )
    pct = (
        emp.burden_pct
        if emp.burden_pct is not None
        else (labor.burden_pct if labor else None)
    )
    # burden_method "payroll": the pay run distributes the ACTUAL employer
    # taxes and job-routed benefit costs by hours (distribute_payroll_burden),
    # so the flat percent is skipped here or the job would carry both.
    if labor is not None and (labor.burden_method or "flat") == "payroll":
        pct = None
    if pct and Decimal(str(pct)) > 0:
        burden = _q(base * Decimal(str(pct)) / Decimal("100"))
        if burden > 0:
            bdebit, bcredit = resolve_line_accounts(
                db, types, code, "labor", None, None, is_burden=True
            )
            jc.lines.append(
                JobCostLine(
                    job_cost_id=jc.id,
                    cost_code_id=code.id if code else None,
                    cost_type="labor",
                    description=f"Labor burden {pct}% — {emp.full_name}",
                    quantity=1,
                    rate=burden,
                    amount=burden,
                    debit_account_id=bdebit,
                    credit_account_id=bcredit,
                    employee_id=emp.id,
                    time_entry_id=entry.id,
                    is_burden=True,
                    line_order=1,
                )
            )
    db.flush()
    post_job_cost(db, jc)
    entry.job_cost_id = jc.id
    return jc


# ---------------------------------------------------------------------------
# Payroll → actual labor burden on jobs (benefits engine seam)
# ---------------------------------------------------------------------------


def _cost_hours(te: TimeEntry) -> Decimal:
    return (
        Decimal(str(te.hours_regular or 0))
        + Decimal(str(te.hours_overtime or 0)) * OT_MULT
        + Decimal(str(te.hours_doubletime or 0)) * DT_MULT
    )


def _spread(total: Decimal, weights: dict) -> dict:
    """Split `total` over weights (key → Decimal), cents-exact: the largest
    weight absorbs the rounding remainder."""
    denom = sum(weights.values(), Decimal("0"))
    if denom <= 0 or total == 0:
        return {}
    out = {k: _q(total * w / denom) for k, w in weights.items()}
    diff = _q(total - sum(out.values(), Decimal("0")))
    if diff:
        top = max(weights, key=lambda k: weights[k])
        out[top] = _q(out[top] + diff)
    return out


PAYROLL_TAXES = "Employer payroll taxes"


def distribute_payroll_burden(db: Session, run) -> Optional[JobCost]:
    """When the labor cost type's burden_method is "payroll", post one Job
    Cost Entry that moves this run's actual labor burden onto jobs:

      employer payroll taxes (SS, Medicare, FUTA, SUTA, state employer)
      + employer-paid benefit codes routed "job_burden"

    per employee, spread over the jobs their time entries in this run hit,
    weighted by cost hours (OT 1.5×, DT 2×). Hours with no job keep their
    share in the pool. Each line is DR job labor burden (tagged job + the
    entry's cost code) / CR the account the payroll entry expensed it to
    (payroll tax expense, or the code's expense account), so the P&L is
    unchanged and the job carries the real cost. Returns None when the
    method is "flat" or nothing distributes."""
    types = cost_type_map(db)
    labor = types.get("labor")
    if labor is None or (labor.burden_method or "flat") != "payroll":
        return None
    from app.models.accounts import Account

    tax_expense = (
        db.query(Account).filter(Account.account_number == "6120").first()
        or db.query(Account).filter(Account.account_number == "6000").first()
    )
    benefit_expense_fallback = (
        db.query(Account).filter(Account.account_number == "6150").first()
        or tax_expense
    )
    if tax_expense is None:
        raise DataProblem(
            "No payroll tax expense account (6120) to distribute burden from"
        )

    jc = JobCost(
        number=next_job_cost_number(db),
        date=run.pay_date,
        job_id=None,
        memo=f"Payroll burden — pay run {run.id} ({run.period_start} to {run.period_end})",
        source="payroll",
    )
    order = 0
    any_line = False
    for stub in run.stubs:
        entries = (
            db.query(TimeEntry)
            .filter(
                TimeEntry.pay_run_id == run.id,
                TimeEntry.employee_id == stub.employee_id,
            )
            .all()
        )
        if not entries:
            continue
        weights: dict = {}
        for te in entries:
            h = _cost_hours(te)
            if h <= 0:
                continue
            key = (te.job_id, te.cost_code_id)
            weights[key] = weights.get(key, Decimal("0")) + h
        if not weights:
            continue
        emp = stub.employee or db.get(Employee, stub.employee_id)
        who = emp.full_name if emp else stub.employee_id
        sources = []
        taxes = (
            Decimal(str(stub.employer_ss_tax or 0))
            + Decimal(str(stub.employer_medicare_tax or 0))
            + Decimal(str(stub.futa_tax or 0))
            + Decimal(str(stub.suta_tax or 0))
            + Decimal(str(stub.state_other_employer or 0))
        )
        if taxes > 0:
            sources.append((PAYROLL_TAXES, tax_expense.id, _q(taxes)))
        for b in stub.benefits:
            if (b.burden_routing or "fringe_pool") != "job_burden":
                continue
            amt = _q(Decimal(str(b.employer_amount or 0)))
            if amt <= 0:
                continue
            sources.append(
                (
                    f"{b.name} ({b.code})",
                    b.expense_account_id or benefit_expense_fallback.id,
                    amt,
                )
            )
        for label, credit_acct, amount in sources:
            for (job_id, code_id), share in _spread(amount, weights).items():
                if job_id is None or share == 0:
                    continue  # the no-job share stays in the pool
                code = db.get(CostCode, code_id) if code_id else None
                debit, _credit = resolve_line_accounts(
                    db, types, code, "labor", None, credit_acct, is_burden=True
                )
                jc.lines.append(
                    JobCostLine(
                        job_id=job_id,
                        cost_code_id=code_id,
                        cost_type="labor",
                        description=(
                            f"{label} — {who}"
                            if label == PAYROLL_TAXES
                            else labor_text.burden_text(label, who)
                        ),
                        quantity=1,
                        rate=share,
                        amount=share,
                        debit_account_id=debit,
                        credit_account_id=credit_acct,
                        employee_id=stub.employee_id,
                        is_burden=True,
                        line_order=order,
                    )
                )
                order += 1
                any_line = True
    if not any_line:
        return None
    db.add(jc)
    db.flush()
    post_job_cost(db, jc)
    return jc


# ---------------------------------------------------------------------------
# Allocations: spread one amount across jobs
# ---------------------------------------------------------------------------


def job_costs_by_type(
    db: Session,
    job_ids: list[int],
    start_date: Optional[date],
    end_date: Optional[date],
) -> dict[int, dict[str, Decimal]]:
    """{job id: {cost type code: cost}} posted to each job in the period,
    from the same lines Costs to date reads (cost-of-goods and expense
    accounts, the WIP entry and every allocation's postings left out), each
    under its effective cost type as the job's Cost Detail puts it: the
    line's own, else its cost code's, else the one type whose default
    account it posted to (#1501), and a type the company no longer has, or
    none, under Other (#1567). A read: seeds nothing."""
    from app.services import cash_basis
    from app.services.jobs_service import allocation_entry

    types = read_cost_type_map(db)
    code_types = dict(db.query(CostCode.id, CostCode.cost_type).all())
    type_by_account = account_cost_types(types)
    job = job_attribution().label("job")
    q = (
        db.query(
            job,
            TransactionLine.cost_type,
            TransactionLine.cost_code_id,
            TransactionLine.account_id,
            sqlfunc.coalesce(sqlfunc.sum(TransactionLine.debit), 0),
            sqlfunc.coalesce(sqlfunc.sum(TransactionLine.credit), 0),
        )
        .select_from(TransactionLine)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .join(Account, TransactionLine.account_id == Account.id)
        .filter(
            Account.account_type.in_((AccountType.COGS, AccountType.EXPENSE)),
            job_attribution().in_(job_ids),
            not_wip_entry(),
            ~allocation_entry(),
        )
    )
    if start_date:
        q = q.filter(Transaction.date >= start_date)
    if end_date:
        q = q.filter(Transaction.date <= end_date)
    rows = (
        q.group_by(
            "job",
            TransactionLine.cost_type,
            TransactionLine.cost_code_id,
            TransactionLine.account_id,
        )
        .execution_options(**cash_basis.reading("accrual"))
        .all()
    )
    out: dict[int, dict[str, Decimal]] = {}
    for job_id, line_ct, code_id, acct_id, dr, cr in rows:
        t = line_ct or code_types.get(code_id) or type_by_account.get(acct_id)
        t = t if t in types else "other"
        cell = out.setdefault(int(job_id), {})
        cell[t] = cell.get(t, Decimal("0")) + Decimal(str(dr)) - Decimal(str(cr))
    return out


SUBCONTRACT = "subcontract"
MATERIAL = "material"


def self_performed_percents(
    db: Session, leave_out_material: bool = False
) -> dict[str, Decimal]:
    """Self-performed costs as cost-type percents: every type in full but
    Subcontract (and Material, when it is left out too), which count
    nothing."""
    left_out = {SUBCONTRACT} | ({MATERIAL} if leave_out_material else set())
    return {
        code: Decimal("0") if code in left_out else Decimal("100")
        for code in read_cost_type_map(db)
    }


def cost_type_percents(
    db: Session, given: Optional[dict[str, Decimal]]
) -> dict[str, Decimal]:
    """The percent each of the company's cost types counts at, for
    allocating by cost type (#1567): the one given, else 100. Each is 0 to
    100 and at least one is above 0; a type the company does not have is
    refused by name."""
    types = read_cost_type_map(db)
    out = {code: Decimal("100") for code in types}
    for code, raw in (given or {}).items():
        if code not in types:
            raise DataProblem(
                said("{} is not a cost type. The cost types are ", code)
                + said("{}.", ", ".join(types))
            )
        try:
            pct = Decimal(str(raw))
            if not pct.is_finite():
                raise ArithmeticError
        except ArithmeticError:
            raise DataProblem(
                said("{}'s weight is not a number: ", types[code].name)
                + "a cost type's weight is a percent from 0 to 100."
            )
        if pct < 0 or pct > 100:
            raise DataProblem(
                said("{}'s weight is ", types[code].name)
                + said("{}%", f"{pct.normalize():f}")
                + ": a cost type's weight is a percent from 0 to 100."
            )
        out[code] = pct
    if not any(p > 0 for p in out.values()):
        raise DataProblem(
            "Every cost type's weight is 0%, so no cost would count. Give at "
            "least one cost type a weight above 0."
        )
    return out


def _weighted_costs(
    db: Session,
    job_ids: list[int],
    start_date: Optional[date],
    end_date: Optional[date],
    percents: dict[str, Decimal],
) -> dict[int, Decimal]:
    """Each job's cost in the period with each cost type counted at its
    percent, to the cent; jobs that come to nothing above zero are left
    out."""
    out = {}
    for job_id, by_type in job_costs_by_type(db, job_ids, start_date, end_date).items():
        base = _q(
            sum(
                (
                    amt * percents.get(t, Decimal("0")) / Decimal("100")
                    for t, amt in by_type.items()
                ),
                Decimal("0"),
            )
        )
        if base > 0:
            out[job_id] = base
    return out


def allocation_weights(
    db: Session,
    method: str,
    job_ids: list[int],
    start_date: Optional[date],
    end_date: Optional[date],
    explicit: Optional[dict[int, Decimal]] = None,
    *,
    type_percents: Optional[dict[str, Decimal]] = None,
    leave_out_material: bool = False,
) -> dict[int, Decimal]:
    if method == "self_performed":
        return _weighted_costs(
            db,
            job_ids,
            start_date,
            end_date,
            self_performed_percents(db, leave_out_material),
        )
    if method == "cost_type":
        return _weighted_costs(
            db, job_ids, start_date, end_date, cost_type_percents(db, type_percents)
        )
    if method == "percent":
        return {
            j: Decimal(str(w))
            for j, w in (explicit or {}).items()
            if Decimal(str(w)) > 0
        }
    if method == "equal":
        return {j: Decimal("1") for j in job_ids}
    if method == "hours":
        q = db.query(
            TimeEntry.job_id,
            sqlfunc.coalesce(
                sqlfunc.sum(
                    TimeEntry.hours_regular
                    + TimeEntry.hours_overtime
                    + TimeEntry.hours_doubletime
                ),
                0,
            ),
        ).filter(TimeEntry.job_id.in_(job_ids), moves_costs())
        if start_date:
            q = q.filter(TimeEntry.date >= start_date)
        if end_date:
            q = q.filter(TimeEntry.date <= end_date)
        return {
            int(j): Decimal(str(h)) for j, h in q.group_by(TimeEntry.job_id).all() if h
        }
    # revenue / costs from posted lines. What earlier allocations put on the
    # jobs is no part of either (#1567): counted, a second run over the same
    # dates would weigh each job by the overhead it was already given.
    from app.services.jobs_service import job_profitability

    rows = job_profitability(
        db,
        start_date,
        end_date,
        job_ids=job_ids,
        include_no_job=False,
        include_wip=False,
        include_allocations=False,
    )
    key = "income" if method == "revenue" else "total_costs"
    return {r["job_id"]: Decimal(str(r[key])) for r in rows if r[key] and r[key] > 0}


# The ways an allocation is spread, as the allocation screen names them, in
# the order its preview puts them side by side (#1567).
ALLOCATION_LABELS = {
    "hours": "Labor hours in the period",
    "revenue": "Revenue in the period",
    "costs": "Costs to date in the period",
    "self_performed": "Self-performed costs in the period",
    "cost_type": "Costs weighted by cost type in the period",
    "equal": "Equally",
    "percent": "Weights below",
}


# What an allocation with no memo says of how it was divided. The method's
# own word reads for most ("by costs"); for these two it did not ("by
# percent" for the way the form calls Weights below, "by equal"; round 15).
_ALLOCATION_WORDS = {
    "percent": "by the weights given",
    "equal": "in equal shares",
}


def allocation_words(method: str) -> str:
    return _ALLOCATION_WORDS.get(method, f"by {method}")


def _period_words(start_date: Optional[date], end_date: Optional[date]) -> str:
    if start_date and end_date:
        return f"from {start_date.isoformat()} to {end_date.isoformat()}"
    if start_date:
        return f"since {start_date.isoformat()}"
    if end_date:
        return f"through {end_date.isoformat()}"
    return "to date"


def nothing_to_spread_by(
    method: str,
    start_date: Optional[date],
    end_date: Optional[date],
    leave_out_material: bool = False,
) -> str:
    """The sentence for an allocation whose base is zero: no job has any of
    what the method weighs by, so there is nothing to divide by (#1567)."""
    if method == "percent":
        return (
            "Every job's weight is 0, so there is nothing to spread the amount "
            "by. Give at least one job a weight above 0."
        )
    if method == "equal":
        return "No jobs to allocate to."
    what = {
        "hours": "labor hours",
        "revenue": "revenue",
        "costs": "costs",
        "self_performed": (
            "self-performed costs (costs other than subcontract and material)"
            if leave_out_material
            else "self-performed costs (costs other than subcontract)"
        ),
        "cost_type": "costs on a cost type weighted above 0%",
    }.get(method, "costs")
    return (
        f"None of the chosen jobs has {what} {_period_words(start_date, end_date)}, "
        "so there is nothing to spread the amount by. Pick another way to "
        "spread it, or another period."
    )


def _pct_words(pct: Decimal) -> str:
    return f"{Decimal(pct).normalize():f}%"


def allocation_basis(
    db: Session,
    method: str,
    start_date: Optional[date],
    end_date: Optional[date],
    type_percents: Optional[dict[str, Decimal]] = None,
    leave_out_material: bool = False,
) -> Optional[str]:
    """How a self-performed or cost-type allocation was figured, in a
    sentence kept on the entry, so a later reader sees the period and the
    percents it ran on (#1567). None for the other ways, whose entries read
    as they always have."""
    if method not in ("self_performed", "cost_type"):
        return None
    types = read_cost_type_map(db)
    when = _period_words(start_date, end_date)
    if method == "self_performed":
        left = [SUBCONTRACT] + ([MATERIAL] if leave_out_material else [])
        names = " and ".join(types[c].name if c in types else c for c in left)
        text = f"Allocated by self-performed costs {when} ({names} left out)"
    else:
        percents = cost_type_percents(db, type_percents)
        ordered = sorted(types.values(), key=lambda t: (t.sort_order, t.code))
        text = f"Allocated by costs weighted by cost type {when}: " + ", ".join(
            f"{t.name} {_pct_words(percents[t.code])}" for t in ordered
        )
    # a journal line's description holds 300 characters, "Offset: " included
    return text if len(text) <= 280 else text[:279] + "…"


def allocation_shares(
    amount: Decimal, weights: dict[int, Decimal]
) -> list[tuple[int, Decimal]]:
    """[(job id, share)] of `amount` in proportion to `weights`, heaviest
    first (ties by job id), each share to the cent and the rounding
    remainder on the last, so the shares add up to `amount` exactly. The
    allocation posts these and its preview shows these."""
    total_w = sum(weights.values())
    ordered = sorted(weights.items(), key=lambda kv: (-kv[1], kv[0]))
    out: list[tuple[int, Decimal]] = []
    allocated = Decimal("0")
    for i, (job_id, w) in enumerate(ordered):
        share = _q(amount * w / total_w)
        if i == len(ordered) - 1:
            share = amount - allocated  # rounding remainder to the last job
        allocated += share
        out.append((job_id, share))
    return out


def allocation_preview(
    db: Session,
    *,
    amount: Decimal,
    job_ids: list[int],
    start_date: Optional[date],
    end_date: Optional[date],
    explicit: Optional[dict[int, Decimal]] = None,
    type_percents: Optional[dict[str, Decimal]] = None,
    leave_out_material: bool = False,
) -> dict:
    """What each job would get under each way of spreading `amount`, side by
    side, before anything posts (#1567). A read: it writes nothing, seeds
    nothing and posts nothing. Each method lists, per job it gives a share
    to, the figure it weighs the job by (`base`) and the share, the shares
    adding up to `amount` exactly as the allocation would post them; or the
    sentence an allocation by it would be refused with (`refusal`)."""
    amount = _q(amount)
    if amount <= 0:
        raise DataProblem("Allocation amount must be positive")
    terms = terms_from_db(db)
    jobs = db.query(Job).filter(Job.id.in_(job_ids)).all() if job_ids else []
    methods = []
    for method, label in ALLOCATION_LABELS.items():
        entry = {
            "method": method,
            "label": terms.text(label),
            "basis": None,
            "shares": [],
            "total": Decimal("0"),
            "refusal": None,
        }
        try:
            weights = allocation_weights(
                db,
                method,
                job_ids,
                start_date,
                end_date,
                explicit,
                type_percents=type_percents,
                leave_out_material=leave_out_material,
            )
            entry["basis"] = allocation_basis(
                db, method, start_date, end_date, type_percents, leave_out_material
            )
        except DataProblem as exc:
            # cost-type weights that cannot be used: that column says why
            entry["refusal"] = terms.text(str(exc))
            methods.append(entry)
            continue
        if weights:
            shares = allocation_shares(amount, weights)
            entry["shares"] = [
                {"job_id": j, "base": weights[j], "share": s} for j, s in shares
            ]
            entry["total"] = sum((s for _j, s in shares), Decimal("0"))
        else:
            entry["refusal"] = terms.text(
                nothing_to_spread_by(method, start_date, end_date, leave_out_material)
            )
        methods.append(entry)
    return {
        "amount": amount,
        "start_date": start_date,
        "end_date": end_date,
        "jobs": [
            {"job_id": j.id, "job_name": j.full_name}
            for j in sorted(jobs, key=lambda j: (j.full_name or "").lower())
        ],
        "methods": methods,
    }


def allocate_cost(
    db: Session,
    *,
    txn_date: date,
    amount: Decimal,
    method: str,
    job_ids: list[int],
    cost_code_id: Optional[int],
    cost_type: Optional[str],
    debit_account_id: Optional[int],
    credit_account_id: Optional[int],
    memo: Optional[str],
    start_date: Optional[date],
    end_date: Optional[date],
    explicit: Optional[dict[int, Decimal]] = None,
    refuse_controls: bool = False,
    type_percents: Optional[dict[str, Decimal]] = None,
    leave_out_material: bool = False,
) -> JobCost:
    amount = _q(amount)
    if amount <= 0:
        raise DataProblem("Allocation amount must be positive")
    weights = allocation_weights(
        db,
        method,
        job_ids,
        start_date,
        end_date,
        explicit,
        type_percents=type_percents,
        leave_out_material=leave_out_material,
    )
    if not weights:
        raise DataProblem(
            nothing_to_spread_by(method, start_date, end_date, leave_out_material)
        )
    # how a cost-based run was figured rides on the entry (#1567): its memo
    # when none is typed, and every line's description
    basis = allocation_basis(
        db, method, start_date, end_date, type_percents, leave_out_material
    )
    types = cost_type_map(db)
    code = db.get(CostCode, cost_code_id) if cost_code_id else None
    debit, credit = resolve_line_accounts(
        db, types, code, cost_type, debit_account_id, credit_account_id
    )
    if refuse_controls:
        # a person's allocation, as a person's entry (#897)
        from app.services.journal_controls import JOB_COST, refuse_control_line

        for acct_id in (debit, credit):
            refuse_control_line(
                db, db.get(Account, acct_id), 1, JOB_COST, label="The allocation"
            )
    jc = JobCost(
        number=next_job_cost_number(db),
        date=txn_date,
        job_id=None,
        memo=memo or basis or f"Allocation {allocation_words(method)}",
        source="allocation",
    )
    db.add(jc)
    db.flush()
    for i, (job_id, share) in enumerate(allocation_shares(amount, weights)):
        jc.lines.append(
            JobCostLine(
                job_cost_id=jc.id,
                job_id=job_id,
                cost_code_id=code.id if code else None,
                cost_type=cost_type or (code.cost_type if code else "other"),
                description=basis or memo or f"Allocated {allocation_words(method)}",
                quantity=1,
                rate=share,
                amount=share,
                debit_account_id=debit,
                credit_account_id=credit,
                line_order=i,
            )
        )
    db.flush()
    post_job_cost(db, jc)
    return jc


# ---------------------------------------------------------------------------
# Budgets
# ---------------------------------------------------------------------------


GC_CODE = "GC"
# The insurance and bond premiums are job costs on their own codes, as general
# conditions are, so the budgeted margin is the fee (est gap 9).
INSURANCE_CODE = "INS"
BOND_CODE = "BOND"


def _markup_cost_code(db: Session, code_text: str, name: str) -> CostCode:
    """The cost code a markup's cost budgets to: a custom code, reused if the
    books already have one, else created (#551)."""
    code = db.query(CostCode).filter(CostCode.code == code_text).first()
    if code is None:
        code = CostCode(code=code_text, name=name, cost_type="other")
        db.add(code)
        db.flush()
    return code


def _markup_spread(bases: list[Decimal], markup_total: Decimal) -> list[Decimal]:
    """Each row's share of the markups, pro rata to its markup base; the last
    row with a base takes the rounding remainder. A row with a negative base
    (an accepted deduct alternate) takes its negative share, so the markup it
    takes off is not pushed onto the other rows."""
    shares = [Decimal("0")] * len(bases)
    base_total = sum(bases, Decimal("0"))
    if not markup_total or not base_total:
        return shares
    with_base = [i for i, b in enumerate(bases) if b != 0]
    assigned = Decimal("0")
    for n, i in enumerate(with_base):
        if n == len(with_base) - 1:
            shares[i] = markup_total - assigned
        else:
            share = _q(markup_total * bases[i] / base_total)
            shares[i] = share
            assigned += share
    return shares


def _estimate_buckets(estimate: Estimate) -> dict[tuple, list[Decimal]]:
    """The estimate's bought scope by (cost_code_id, cost_type): [cost,
    revenue, markup base]."""
    from app.services.estimating import included_lines, markup_base_amount

    markup_allowances = bool(estimate.markup_allowances)
    totals: dict[tuple, list[Decimal]] = {}
    for ln in included_lines(estimate):
        qty = Decimal(str(ln.quantity or 0))
        kind = ln.line_kind or "base"
        if kind == "allowance":
            cost = _q(ln.amount or 0)
        elif ln.unit_cost is not None:
            cost = _q(qty * Decimal(str(ln.unit_cost)))
        else:
            cost = Decimal("0")
        rev = _q(ln.amount or 0)
        base = markup_base_amount(ln, markup_allowances)
        bucket = totals.setdefault(
            (ln.cost_code_id, ln.cost_type),
            [Decimal("0"), Decimal("0"), Decimal("0")],
        )
        bucket[0] += cost
        bucket[1] += rev
        bucket[2] += base
    return totals


def estimate_markup_shares(estimate: Estimate) -> dict[tuple, Decimal]:
    """The markup revenue the budget spreads onto each (cost_code_id,
    cost_type) row of the estimate, as budgets_from_estimate spreads it."""
    from app.services.estimating import estimate_totals

    totals = _estimate_buckets(estimate)
    keys = list(totals)
    shares = _markup_spread(
        [totals[k][2] for k in keys], estimate_totals(estimate)["markup_total"]
    )
    return dict(zip(keys, shares))


def budgets_from_estimate(db: Session, job: Job, estimate: Estimate) -> list[JobBudget]:
    """One budget row per cost code on the estimate: cost = qty × unit cost
    (0 when no cost is entered — budgeting the sale price as cost would
    hide the margin), revenue = the line amount plus the row's share of the
    markups. An ALLOWANCE line budgets its amount as cost (a budgeted figure
    for undesigned work is spent, not marked up), even with no unit cost.

    Construction lines are priced at cost, so the markups (general conditions,
    insurance, fee, bond) are the only budgeted margin; they are distributed
    across the rows' revenue pro rata to each row's share of the markup base
    (rows with no markup-able cost get none; an accepted deduct alternate
    takes its negative share), with the rounding remainder on the last such
    row, so Σ revenue == the pre-tax bid total. A code the
    operator budgeted by hand keeps its own row AND its own share: that share
    is not pushed onto the other rows.

    General conditions, insurance and bond are both revenue and cost: each
    markup is spread as revenue like the fee, and its amount is also budgeted
    as a COST on its own row ("GC", "INS", "BOND") so the job carries it and
    the budgeted margin is the fee.

    Lines without a code roll into a whole-job row. Re-seeding replaces the
    estimate rows; a row the operator edited by hand (source "manual") wins and
    is left alone."""
    # Key on (cost_code_id, cost_type): a line carries its own type (#550), and
    # the budget's unique key allows both a code and a type on one row. Only
    # the bought scope seeds a budget — a unit-price line is a rate card and an
    # un-accepted alternate is not scope yet (#551).
    from app.services.estimating import estimate_totals

    est_totals = estimate_totals(estimate)
    totals = _estimate_buckets(estimate)
    db.query(JobBudget).filter(
        JobBudget.job_id == job.id, JobBudget.source == "estimate"
    ).delete()
    manual_codes = {
        r.cost_code_id
        for r in db.query(JobBudget)
        .filter(
            JobBudget.job_id == job.id,
            JobBudget.cost_type.is_(None),
            JobBudget.source == "manual",
        )
        .all()
    }
    # Distribute the markups across ALL the estimate's rows pro rata to their
    # share of the markup base; the last row with a base takes the rounding
    # remainder. A manual-owned code is distributed to like any other, then
    # skipped below, so its share stays on its own row (hand-budgeted) rather
    # than landing on the others.
    entries = [
        (code_id, ctype, cost, rev, base)
        for (code_id, ctype), (cost, rev, base) in totals.items()
    ]
    markup_rev = _markup_spread([e[4] for e in entries], est_totals["markup_total"])
    # (code, type, cost, revenue) for each row that will seed; manual-owned
    # codes are left alone.
    seeded = [
        (code_id, ctype, cost, _q(rev + markup_rev[i]))
        for i, (code_id, ctype, cost, rev, _base) in enumerate(entries)
        if code_id not in manual_codes
    ]
    # General conditions, insurance and bond also carry cost: each amount is
    # budgeted on its own code (merged into a line already coded and typed
    # the same). Their revenue is already spread across the rows above.
    for amount, code_text, name in (
        (est_totals["gc"], GC_CODE, "General Conditions"),
        (est_totals["insurance"], INSURANCE_CODE, "Insurance"),
        (est_totals["bond"], BOND_CODE, "Bond"),
    ):
        if not amount:
            continue
        mk_code = _markup_cost_code(db, code_text, name)
        if mk_code.id in manual_codes:
            continue
        for n, (code_id, ctype, cost, rev) in enumerate(seeded):
            if (code_id, ctype) == (mk_code.id, mk_code.cost_type):
                seeded[n] = (code_id, ctype, cost + amount, rev)
                break
        else:
            seeded.append((mk_code.id, mk_code.cost_type, amount, Decimal("0")))
    rows = []
    for code_id, ctype, cost, rev in seeded:
        row = JobBudget(
            job_id=job.id,
            cost_code_id=code_id,
            cost_type=ctype,
            amount=cost,
            revenue_amount=rev,
            source="estimate",
            estimate_id=estimate.id,
        )
        db.add(row)
        rows.append(row)
    db.flush()
    return rows


# ---------------------------------------------------------------------------
# Drill-down: budget vs actual tree
# ---------------------------------------------------------------------------


def _blank() -> dict:
    return {
        "original": Decimal("0"),
        "changes": Decimal("0"),
        "committed": Decimal("0"),
        "actual": Decimal("0"),
        "est_revenue": Decimal("0"),
        "act_revenue": Decimal("0"),
    }


def _finish(f: dict, deducts: bool = False) -> dict:
    """The derived columns of a node. With `deducts` (construction), a node
    whose budget is below zero (an accepted deduct alternate with nothing in
    its code to deduct from) projects that budget: the cost the job will not
    spend, so it reads no variance until cost posts against it."""
    revised = f["original"] + f["changes"]
    projected = f["actual"] + f["committed"]
    if deducts and revised < 0:
        projected += revised
    variance = revised - projected
    out = {k: float(v) for k, v in f.items()}
    out.update(
        {
            "revised": float(revised),
            "projected": float(projected),
            "variance": float(variance),
            "pct_used": (float(projected / revised * 100) if revised else None),
            "revenue_diff": float(f["act_revenue"] - f["est_revenue"]),
        }
    )
    return out


def _with_uncommitted(totals: dict, extra: Decimal, before=Decimal("0")) -> dict:
    """`totals` with the budget not yet committed added to projected final
    cost (and variance and % used following it). `before`, the job's cost
    posted before a dated run's start, goes in too: projected final cost is
    the whole job's, whatever period the actuals are read for."""
    projected = (
        Decimal(str(totals["actual"]))
        + Decimal(str(totals["committed"]))
        + extra
        + before
    )
    revised = Decimal(str(totals["revised"]))
    return {
        **totals,
        "uncommitted_budget": float(extra),
        "cost_before_period": float(before),
        "projected": float(projected),
        "variance": float(revised - projected),
        "pct_used": float(projected / revised * 100) if revised else None,
    }


def projected_with_budget(
    db: Session, job_id: int, totals: dict, start_date=None, end_date=None
) -> dict:
    """A contractor's job totals with projected final cost as the job's
    Overview reads it: actual + committed + the budget nothing has taken up
    yet (uncommitted_budget), and, on a run dated from a start, the cost
    posted before it. Budget vs Actual, its exports and the cost tree all
    take it, so their Projected and Variance agree."""
    before = Decimal("0")
    if start_date is not None:
        q = (
            db.query(
                sqlfunc.coalesce(
                    sqlfunc.sum(TransactionLine.debit - TransactionLine.credit), 0
                )
            )
            .join(Transaction, TransactionLine.transaction_id == Transaction.id)
            .join(Account, TransactionLine.account_id == Account.id)
            .filter(
                job_attribution() == job_id,
                Account.account_type.in_((AccountType.COGS, AccountType.EXPENSE)),
                not_wip_entry(),
                Transaction.date < start_date,
            )
        )
        before = _q(Decimal(str(q.scalar() or 0)))
    return _with_uncommitted(totals, uncommitted_budget(db, job_id, end_date), before)


def budget_rows(
    db: Session, job_ids: list[int], as_of: Optional[date] = None
) -> list[JobBudget]:
    """The jobs' budget rows in effect on `as_of`: every row, less those a
    change order wrote that takes effect after the date (co_effective_date,
    the day the revenue side reads it on too), plus the rows of a change
    order that stood on the date and was voided since (voiding deleted
    them; they are rebuilt from its frozen lines, not stored). A change row
    from before the link to its change order counts on every date. None:
    every row."""
    if not job_ids:
        return []
    rows = db.query(JobBudget).filter(JobBudget.job_id.in_(job_ids)).all()
    if as_of is None:
        return rows
    rows = rows + _voided_change_rows(db, job_ids, as_of)
    co_ids = {r.change_order_id for r in rows} - {None}
    if not co_ids:
        return rows
    from app.models.change_orders import ChangeOrder
    from app.services.change_orders import co_effective_date

    later = {
        co.id
        for co in db.query(ChangeOrder).filter(ChangeOrder.id.in_(co_ids))
        if (co_effective_date(co) or as_of) > as_of
    }
    return [r for r in rows if r.change_order_id not in later]


def _voided_change_rows(db: Session, job_ids: list[int], as_of: date) -> list:
    """The budget rows the change orders voided after `as_of` (that stood
    on it) had written, as Approve wrote them: plain read-only records, not
    added to the session."""
    from types import SimpleNamespace

    from app.services.change_orders import _budget_deltas, _writes_budget
    from app.services.job_reports import voided_since

    out = []
    for co in voided_since(db, job_ids, as_of):
        if not _writes_budget(co):
            continue
        with_revenue = co.kind == "owner" and co.funding == "contract"
        for (code_id, ctype), (cost, rev) in _budget_deltas(
            db, co.job_id, co, with_revenue
        ).items():
            cost, rev = _q(cost), _q(rev)
            if cost == 0 and rev == 0:
                continue
            out.append(
                SimpleNamespace(
                    id=None,
                    job_id=co.job_id,
                    cost_code_id=code_id,
                    cost_type=ctype,
                    amount=cost,
                    revenue_amount=rev,
                    source="change",
                    locked=True,
                    change_order_id=co.id,
                    estimate_id=None,
                )
            )
    return out


_OPEN_PO = (POStatus.SENT, POStatus.PARTIAL, POStatus.RECEIVED)


def commitment_lines(
    db: Session, job_ids: list[int], as_of: Optional[date] = None
) -> list[dict]:
    """Every line of the jobs' issued commitments (a line's job is its own,
    else the header's): job, code, cost type, its amount, what is billed on
    it and what is still committed (amount less billed, on an open
    commitment). With `as_of`, as Commitment Status reads that day: a
    commitment dated by then, a sub change order's line only once that
    change order is in effect, billed less the linked bill lines dated after
    it, and a closed commitment still open when a bill after the date closed
    it."""
    from app.models.bills import Bill, BillLine, BillStatus
    from app.models.change_orders import ChangeOrder
    from app.services.change_orders import co_effective_date

    if not job_ids:
        return []
    line_job = sqlfunc.coalesce(PurchaseOrderLine.job_id, PurchaseOrder.job_id)
    q = (
        db.query(PurchaseOrderLine, PurchaseOrder, line_job)
        .join(PurchaseOrder, PurchaseOrderLine.purchase_order_id == PurchaseOrder.id)
        .filter(line_job.in_(job_ids), PurchaseOrder.status != POStatus.DRAFT)
    )
    if as_of is not None:
        q = q.filter(PurchaseOrder.date <= as_of)
    found = q.all()
    later_billed: dict = {}
    billed_later_po: set = set()
    later_co: set = set()
    if as_of is not None and found:
        line_ids = [ln.id for ln, _po, _j in found]
        for line_id, amount in (
            db.query(BillLine.purchase_order_line_id, sqlfunc.sum(BillLine.amount))
            .join(Bill, BillLine.bill_id == Bill.id)
            .filter(
                BillLine.purchase_order_line_id.in_(line_ids),
                Bill.status.notin_((BillStatus.VOID, BillStatus.DRAFT)),
                Bill.date > as_of,
            )
            .group_by(BillLine.purchase_order_line_id)
        ):
            later_billed[line_id] = Decimal(str(amount or 0))
        po_ids = {po.id for _ln, po, _j in found}
        billed_later_po = {
            po_id
            for (po_id,) in db.query(Bill.po_id).filter(
                Bill.po_id.in_(po_ids),
                Bill.status.notin_((BillStatus.VOID, BillStatus.DRAFT)),
                Bill.date > as_of,
                sqlfunc.coalesce(Bill.retainage_released, 0) == 0,
            )
        }
        co_ids = {ln.change_order_id for ln, _po, _j in found} - {None}
        later_co = {
            co.id
            for co in db.query(ChangeOrder).filter(ChangeOrder.id.in_(co_ids))
            if (co_effective_date(co) or as_of) > as_of
        }
    # Lines a sub change order added that stood on the date and were voided
    # since: the void removed them, but that day they were committed.
    voided: dict = {}
    if as_of is not None:
        from app.services.job_reports import sub_lines_voided_since

        po_q = db.query(PurchaseOrder).filter(
            PurchaseOrder.job_id.in_(job_ids),
            PurchaseOrder.status != POStatus.DRAFT,
            PurchaseOrder.date <= as_of,
        )
        pos = {po.id: po for po in po_q}
        voided = sub_lines_voided_since(db, set(pos), as_of)
        billed_later_po |= set(voided)
    out = []
    for po_id, lines in voided.items():
        po = pos[po_id]
        is_open = po.status in _OPEN_PO or po.status == POStatus.CLOSED
        for ln in lines:
            amount = Decimal(str(ln.amount or 0))
            out.append(
                {
                    "job_id": int(po.job_id),
                    "cost_code_id": ln.cost_code_id,
                    "cost_type": ln.cost_type,
                    "amount": amount,
                    "billed": Decimal("0"),
                    "remaining": amount if is_open else Decimal("0"),
                }
            )
    for ln, po, job_id in found:
        if ln.change_order_id in later_co:
            continue
        amount = Decimal(str(ln.amount or 0))
        billed = Decimal(str(ln.billed_amount or 0)) - later_billed.get(ln.id, 0)
        is_open = po.status in _OPEN_PO or (
            po.status == POStatus.CLOSED and po.id in billed_later_po
        )
        out.append(
            {
                "job_id": int(job_id),
                "cost_code_id": ln.cost_code_id,
                "cost_type": ln.cost_type,
                "amount": amount,
                "billed": billed,
                "remaining": amount - billed if is_open else Decimal("0"),
            }
        )
    return out


def uncommitted_budget(db: Session, job_id: int, end_date: Optional[date] = None):
    """The budget no commitment or cost has taken up yet, per cost code and
    summed: for each code, its revised budget (every cost type) less the cost
    posted to it and the commitment still to bill, never below zero. A trade
    the job has not bought is spend still to come, not a saving. Cost types
    net within a code, so a trade bid as subcontract and bought as material
    does not leave its whole budget uncommitted, and budget with no code
    shares one cell with the cost and commitments that have none (the cost-to-
    complete forecast's Unassigned cell). Job to date: a budget has no
    period; cost, the change orders' budgets and commitments are counted as
    of `end_date`. A code whose budget is below zero (a deduct alternate)
    takes its budget off what the others have still to come, never below
    zero. A job closed by then is finished: nothing is left to spend."""
    from app.services.job_reports import job_closed_by

    job = db.get(Job, job_id)
    if job is not None and job_closed_by(job, end_date):
        return Decimal("0.00")
    code_ids = {c.id for c in db.query(CostCode.id)}

    def cell(code_id):
        return code_id if code_id in code_ids else None

    cells: dict = {}  # code id | None → budget less cost less commitment
    budget: dict = {}  # code id | None → its budget

    for b in budget_rows(db, [job_id], end_date):
        k = cell(b.cost_code_id)
        amount = Decimal(str(b.amount or 0))
        cells[k] = cells.get(k, Decimal("0")) + amount
        budget[k] = budget.get(k, Decimal("0")) + amount

    cost_q = (
        db.query(
            TransactionLine.cost_code_id,
            sqlfunc.coalesce(
                sqlfunc.sum(TransactionLine.debit - TransactionLine.credit), 0
            ),
        )
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .join(Account, TransactionLine.account_id == Account.id)
        .filter(
            job_attribution() == job_id,
            Account.account_type.in_((AccountType.COGS, AccountType.EXPENSE)),
            not_wip_entry(),
        )
    )
    if end_date:
        cost_q = cost_q.filter(Transaction.date <= end_date)
    for code_id, amount in cost_q.group_by(TransactionLine.cost_code_id):
        cells[cell(code_id)] = cells.get(cell(code_id), Decimal("0")) - Decimal(
            str(amount or 0)
        )

    for ln in commitment_lines(db, [job_id], end_date):
        k = cell(ln["cost_code_id"])
        cells[k] = cells.get(k, Decimal("0")) - ln["remaining"]
    to_come = sum(
        (v for k, v in cells.items() if v > 0 and budget.get(k, 0) >= 0),
        Decimal("0"),
    )
    deducts = sum((v for v in budget.values() if v < 0), Decimal("0"))
    return _q(max(to_come + deducts, Decimal("0")))


def _is_construction(db: Session) -> bool:
    from app.services.terminology import terms_from_db

    return terms_from_db(db).is_construction


def voided_invoice_line_dims(db: Session, lines) -> dict:
    """{line id: (cost_code_id, cost_type)} for the lines of an invoice's
    void posted before the void carried each line's code and type
    (NEW-262, 2.32.0 gate): read as the line of the invoice it reverses, so
    a company voided under an older build reads right with no migration.

    `lines` is [(TransactionLine, Transaction, Account)]. A line of an
    "invoice_void" entry with no code and no type is paired with a line of
    the invoice's own posting on the same account, its debit and credit
    swapped and its memo the void's ("VOID: " + the original's), each
    original line used once. Lines that are alike in all of those but the
    code read in posting order; any pairing of them nets each row to the
    same figure, since each void line takes back one original line's
    amount whole. A line that pairs with nothing (a late fee's, a cost of
    goods reversal) keeps its own."""
    from app.models.invoices import Invoice

    void_ids = {
        txn.source_id
        for ln, txn, _acct in lines
        if txn.source_type == "invoice_void"
        and ln.cost_code_id is None
        and not ln.cost_type
    }
    if not void_ids:
        return {}
    rows = (
        db.query(Invoice.id, Invoice.transaction_id, Invoice.job_id)
        .filter(Invoice.id.in_(void_ids), Invoice.transaction_id.isnot(None))
        .all()
    )
    postings = {inv_id: txn_id for inv_id, txn_id, _job in rows}
    if not postings:
        return {}
    header_job = {txn_id: job for _inv, txn_id, job in rows}
    pool: dict = {}
    for ol in (
        db.query(TransactionLine)
        .filter(TransactionLine.transaction_id.in_(set(postings.values())))
        .order_by(TransactionLine.id)
    ):
        if ol.cost_code_id is None and not ol.cost_type:
            continue
        # a line on another job than the invoice's: the old void put its
        # reversal on the invoice's job, which this does not move
        if ol.job_id is not None and ol.job_id != header_job[ol.transaction_id]:
            continue
        key = (
            ol.transaction_id,
            ol.account_id,
            Decimal(str(ol.debit or 0)),
            Decimal(str(ol.credit or 0)),
            void_line_memo(ol.description),
        )
        pool.setdefault(key, []).append((ol.cost_code_id, ol.cost_type))
    out = {}
    for ln, txn, _acct in lines:
        if (
            txn.source_type != "invoice_void"
            or ln.cost_code_id is not None
            or ln.cost_type
            or txn.source_id not in postings
        ):
            continue
        key = (
            postings[txn.source_id],
            ln.account_id,
            Decimal(str(ln.credit or 0)),
            Decimal(str(ln.debit or 0)),
            ln.description or "",
        )
        if pool.get(key):
            out[ln.id] = pool[key].pop(0)
    return out


def _pay_app_invoice_types(db: Session, lines) -> tuple[set, set]:
    """For the income lines of invoices (and their voids) in `lines`: the ids
    of those invoices that came from a pay application, and the (invoice id,
    cost code id) pairs among them whose invoice line names a cost type of
    its own, which keeps it."""
    from app.models.invoices import Invoice, InvoiceLine

    ids = {
        txn.source_id
        for _ln, txn, acct in lines
        if txn.source_type in ("invoice", "invoice_void")
        and acct.account_type == AccountType.INCOME
    }
    if not ids:
        return set(), set()
    pay = {
        i
        for (i,) in db.query(Invoice.id).filter(
            Invoice.id.in_(ids), Invoice.pay_application_id.isnot(None)
        )
    }
    if not pay:
        return set(), set()
    typed = {
        (i, c)
        for i, c in db.query(InvoiceLine.invoice_id, InvoiceLine.cost_code_id).filter(
            InvoiceLine.invoice_id.in_(pay),
            InvoiceLine.cost_type.isnot(None),
            InvoiceLine.cost_type != "",
        )
    }
    return pay, typed


def job_cost_tree(
    db: Session,
    job_id: int,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> dict:
    """The whole drill-down in one call: cost types → code tree → lines,
    every level carrying budget / committed / actual / projected /
    variance and the revenue pair. Budgets and committed cost are
    job-to-date (a budget has no period); actuals honour the period. The WIP
    adjusting entry is not the job's own cost or revenue, so it is left out.

    A contractor's tree reads as of `end_date` throughout: the change
    orders' budgets in effect by then and the commitments as Commitment
    Status reads them that day.

    Revenue sits on the cost code and type its line or budget names (an
    invoice line's own, #1055, else the code's type; a pay application's
    line, which names none, is spread over its code's budgeted revenue by
    type), so every figure in the totals is on a row (#1066); revenue with
    no code and no type is `unassigned_revenue`, a row of its own. A
    contractor's revenue is also compared by section: `revenue_sections`
    puts each section's budgeted and actual revenue beside its budgeted and
    actual cost, the billed markups spread over the sections."""
    construction = _is_construction(db)
    # a contractor's commitments read as of the end date, as Commitment
    # Status does; other companies keep today's open commitments
    dated = construction
    types = read_cost_type_map(db)
    ordered_types = sorted(types.values(), key=lambda t: (t.sort_order, t.code))
    codes = db.query(CostCode).all()
    code_by_id = {c.id: c for c in codes}

    def fin(f: dict) -> dict:
        return _finish(f, deducts=construction)

    # actual cost / revenue lines
    q = (
        db.query(TransactionLine, Transaction, Account)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .join(Account, TransactionLine.account_id == Account.id)
        .filter(
            job_attribution() == job_id,
            Account.account_type.in_(
                (AccountType.INCOME, AccountType.COGS, AccountType.EXPENSE)
            ),
            not_wip_entry(),
        )
    )
    if start_date:
        q = q.filter(Transaction.date >= start_date)
    if end_date:
        q = q.filter(Transaction.date <= end_date)
    lines = q.order_by(Transaction.date, Transaction.id, TransactionLine.id).all()
    void_dims = voided_invoice_line_dims(db, lines)

    # committed = the remaining, unbilled part of each open commitment line
    # (amount − billed_amount), so the number stays "open PO value not yet
    # billed" as partial bills draw it down (#553); a contractor's as of the
    # end date.
    commitments = commitment_lines(db, [job_id], end_date if dated else None)
    committed_rows = [
        (ln["cost_code_id"], ln["cost_type"], ln["remaining"]) for ln in commitments
    ]
    budgets = budget_rows(db, [job_id], end_date if construction else None)

    # Revenue by section (construction): the section a code rolls up to, or
    # None (Unassigned) for a line or budget with no code.
    sections: dict = {}

    def section_of(code_id):
        from app.services.job_reports import _section_id

        return (
            _section_id(code_by_id[code_id], code_by_id)
            if code_id in code_by_id
            else None
        )

    def section_cell(code_id):
        return sections.setdefault(
            section_of(code_id),
            {
                "budget": Decimal("0"),
                "actual": Decimal("0"),
                "est_revenue": Decimal("0"),
                "act_revenue": Decimal("0"),
            },
        )

    # Per-code figures keyed by the EFFECTIVE cost type (#550): the line's own
    # type wins, the code's is the fallback, and a type the cost_types table no
    # longer has is bucketed under "other" so a cost never vanishes. A coded
    # figure therefore lives under exactly one type, so a cost is counted once.
    fig: dict = {}  # ("code", id, type) | ("uncoded", type)
    line_rows: dict = {}

    def eff_type(code_id, line_ct):
        t = line_ct or (
            code_by_id[code_id].cost_type if code_id in code_by_id else None
        )
        if t is None:
            return None
        return t if t in types else "other"

    def key_for(code_id, line_ct):
        t = eff_type(code_id, line_ct)
        if code_id and code_id in code_by_id:
            return ("code", code_id, t or "other")
        return ("uncoded", t or "other")

    # A pay application's invoice line names a cost code and no cost type
    # (an SOV line merges every type the estimate bid it under), so the
    # ledger stamps the code's own type on its revenue. Here that revenue is
    # spread over the types the code's budgets carry revenue on, in
    # proportion to it, as its estimated revenue is; a code with no budgeted
    # revenue keeps it on its own type. The totals, the section table and the
    # ledger are unchanged.
    type_order = {t.code: i for i, t in enumerate(ordered_types)}
    rev_weights: dict = {}
    for b in budgets:
        if b.cost_code_id in code_by_id:
            t = eff_type(b.cost_code_id, b.cost_type) or "other"
            w = rev_weights.setdefault(b.cost_code_id, {})
            w[t] = w.get(t, Decimal("0")) + Decimal(str(b.revenue_amount or 0))
    pay_invoices, typed_pairs = _pay_app_invoice_types(db, lines)
    labels = invoice_doc_labels(db, (txn for _ln, txn, _acct in lines))

    def parts_for(txn, code_id, k, amt):
        if (
            txn.source_type not in ("invoice", "invoice_void")
            or txn.source_id not in pay_invoices
            or k[0] != "code"
            or (txn.source_id, code_id) in typed_pairs
        ):
            return [(k, amt)]
        weights = sorted(
            ((t, w) for t, w in rev_weights.get(code_id, {}).items() if w > 0),
            key=lambda tw: (type_order.get(tw[0], len(type_order)), tw[0]),
        )
        if not weights:
            return [(k, amt)]
        denom = sum((w for _t, w in weights), Decimal("0"))
        out = [(("code", code_id, t), _q(amt * w / denom)) for t, w in weights[:-1]]
        rest = _q(amt - sum((p for _k, p in out), Decimal("0")))
        out.append((("code", code_id, weights[-1][0]), rest))
        return out

    # which of the billable lines are billed to the customer (#1206)
    from app.services.job_cost_billing import journal_line_states

    from app.services.terminology import terms_from_db

    billed_states = journal_line_states(
        db, [(ln, txn) for ln, txn, _ in lines], terms_from_db(db)
    )
    # a cost line with no cost type of its own and no cost code reads under
    # the one cost type whose default account it posted to (#1501)
    type_by_account = account_cost_types(types)
    for ln, txn, acct in lines:
        code_id, line_ct = void_dims.get(ln.id, (ln.cost_code_id, ln.cost_type))
        is_income = acct.account_type == AccountType.INCOME
        if not is_income and eff_type(code_id, line_ct) is None:
            line_ct = type_by_account.get(ln.account_id)
        k = key_for(code_id, line_ct)
        if is_income and k == ("uncoded", "other") and not ln.cost_type:
            # revenue with no cost code and no cost type has a row of its
            # own (#1066), not Other's "No cost code"
            k = ("revenue_uncoded",)
        if is_income:
            amt = Decimal(str(ln.credit)) - Decimal(str(ln.debit))
            # on the code and type the line names (#1055), so every figure
            # in the Total row is on a row above it (#1066); a contractor's
            # revenue is compared by section as well
            if construction:
                section_cell(code_id)["act_revenue"] += amt
            kind = "income"
            parts = parts_for(txn, code_id, k, amt)
        else:
            amt = Decimal(str(ln.debit)) - Decimal(str(ln.credit))
            if construction:
                section_cell(code_id)["actual"] += amt
            kind = "cost"
            parts = [(k, amt)]
        for pk, part in parts:
            fig.setdefault(pk, _blank())[
                "act_revenue" if is_income else "actual"
            ] += part
            line_rows.setdefault(pk, []).append(
                {
                    "transaction_id": txn.id,
                    "date": txn.date.isoformat(),
                    "source_type": txn.source_type,
                    "source_id": txn.source_id,
                    "doc_label": doc_label_for(txn, labels),
                    "reference": txn.reference or "",
                    "description": imported_pay.for_reader(
                        db, txn, ln.description or txn.description or ""
                    ),
                    "account_name": acct.name,
                    "kind": kind,
                    "amount": float(part),
                    "is_billable": bool(ln.is_billable),
                    # "billed" | "part" | None, and the invoices it is on
                    "billed": billed_states.get(ln.id, {}).get("state"),
                    "billed_on": billed_states.get(ln.id, {}).get("invoices"),
                }
            )
    for code_id, line_ct, amt in committed_rows:
        k = key_for(code_id, line_ct)
        fig.setdefault(k, _blank())["committed"] += Decimal(str(amt))
    job_level = _blank()
    type_level: dict[str, dict] = {}
    for b in budgets:
        if b.cost_code_id and b.cost_code_id in code_by_id:
            t = eff_type(b.cost_code_id, b.cost_type) or "other"
            f = fig.setdefault(("code", b.cost_code_id, t), _blank())
        elif b.cost_code_id:
            t = b.cost_type if b.cost_type in types else "other"
            f = fig.setdefault(("uncoded", t), _blank())
        elif b.cost_type:
            t = b.cost_type if b.cost_type in types else "other"
            f = type_level.setdefault(t, _blank())
        else:
            f = job_level
        if b.source == "change":
            f["changes"] += Decimal(str(b.amount))
        else:
            f["original"] += Decimal(str(b.amount))
        f["est_revenue"] += Decimal(str(b.revenue_amount or 0))
        if construction:
            sc = section_cell(b.cost_code_id)
            sc["budget"] += Decimal(str(b.amount))
            sc["est_revenue"] += Decimal(str(b.revenue_amount or 0))

    # build the code tree per cost type with roll-ups. A code node appears
    # under a type when its subtree carries any figure for that type OR the
    # type is the code's own default (so an empty chart still renders its
    # structure); a division may legitimately show under several types, each
    # with only that type's costs.
    def node_for(n, type_code):
        c = n["code"]
        children = [
            cn
            for cn in (node_for(ch, type_code) for ch in n["children"])
            if cn is not None
        ]
        own = fig.get(("code", c.id, type_code), _blank())
        agg = {
            k: own[k] + sum((ch["_raw"][k] for ch in children), Decimal("0"))
            for k in own
        }
        if not any(agg.values()) and c.cost_type != type_code:
            return None
        return {
            "id": c.id,
            "code": c.code,
            "name": c.name,
            "label": c.label,
            "cost_type": c.cost_type,
            "is_active": c.is_active,
            "own": fin(own),
            "figures": fin(agg),
            "lines": line_rows.get(("code", c.id, type_code), []),
            "children": children,
            "_raw": agg,
        }

    tree = code_tree(codes)
    type_nodes = []
    grand = _blank()
    for t in ordered_types:
        roots = [r for r in (node_for(n, t.code) for n in tree) if r is not None]
        uncoded_own = fig.get(("uncoded", t.code), _blank())
        agg = {
            k: uncoded_own[k] + sum((r["_raw"][k] for r in roots), Decimal("0"))
            for k in uncoded_own
        }
        tl = type_level.get(t.code)
        if tl:
            for k in ("original", "changes", "est_revenue"):
                agg[k] += tl[k]
        has_anything = (
            roots or any(v for v in agg.values()) or line_rows.get(("uncoded", t.code))
        )
        if not has_anything:
            continue
        for k in grand:
            grand[k] += agg[k]
        type_nodes.append(
            {
                "cost_type": t.code,
                "name": t.name,
                "is_labor": bool(t.is_labor),
                "figures": fin(agg),
                "codes": roots,
                "uncoded": {
                    "figures": fin(uncoded_own),
                    "lines": line_rows.get(("uncoded", t.code), []),
                },
            }
        )
    # whole-job budgets (no code, no type) sit outside the type branches,
    # and so does revenue with no code and no type (#1066)
    unassigned_revenue = fig.get(("revenue_uncoded",), _blank())
    for k in job_level:
        grand[k] += job_level[k] + unassigned_revenue[k]

    def strip(node):
        node.pop("_raw", None)
        for ch in node.get("children", []):
            strip(ch)

    for t in type_nodes:
        for r in t["codes"]:
            strip(r)
    revenue_sections = None
    if construction:
        _spread_markup_revenue(
            db, job_id, budgets, sections, section_of, start_date, end_date
        )
        revenue_sections = _revenue_sections(sections, code_by_id)
    totals = _finish(grand)
    # A contractor's projected final cost carries the budget nothing has taken
    # up yet, so a trade not bought reads as cost to come, not a saving. It is
    # the whole job's, so a tree dated from a start date adds the cost before.
    if construction:
        totals = projected_with_budget(db, job_id, totals, start_date, end_date)
    # committed_total / billed_to_date ride alongside the committed (remaining)
    # figure, additive (#553): committed stays "not yet billed", while these
    # two carry the whole commitment and what has been billed against it.
    if dated:
        totals["committed_total"] = float(
            _q(sum((ln["amount"] for ln in commitments), Decimal("0")))
        )
        totals["billed_to_date"] = float(
            _q(sum((ln["billed"] for ln in commitments), Decimal("0")))
        )
    else:
        from app.services.jobs_service import commitment_figures

        cf = commitment_figures(db, [job_id]).get(
            job_id, {"committed_total": 0.0, "billed_to_date": 0.0}
        )
        totals["committed_total"] = cf["committed_total"]
        totals["billed_to_date"] = cf["billed_to_date"]
    # Outside construction, committed_total and billed_to_date are
    # whole-commitment figures, not period-scoped like the actuals above. The
    # flag says so for a dated cost tree (#553); a contractor's tree reads
    # them as of its end date.
    totals["commitments_all_time"] = not (dated and end_date is not None)
    out = {
        "job_id": job_id,
        "start_date": start_date.isoformat() if start_date else None,
        "end_date": end_date.isoformat() if end_date else None,
        "types": type_nodes,
        "job_level_budget": fin(job_level),
        "unassigned_revenue": {
            "figures": fin(unassigned_revenue),
            "lines": line_rows.get(("revenue_uncoded",), []),
        },
        "totals": totals,
    }
    if revenue_sections is not None:
        out["revenue_sections"] = revenue_sections
    return out


# The figures a cost tree row is judged by for Hide zero balances (#1052):
# budget (original and changes), committed, actual and the revenue pair.
_ROW_FIGURES = (
    "original",
    "changes",
    "committed",
    "actual",
    "est_revenue",
    "act_revenue",
)


def _row_has_figures(f: dict) -> bool:
    return any(abs(f.get(k) or 0) >= 0.005 for k in _ROW_FIGURES)


def hide_zero_rows(tree: dict) -> dict:
    """The cost tree without the cost codes that carry nothing (Hide zero
    balances, #1052, as #625 on the financial reports): a code with no
    budget, no committed cost, no actual cost and no revenue is left out,
    and a cost type left with nothing goes with it. Its totals are the
    tree's own, untouched, so they read the same either way; a code with a
    figure keeps its parent, whose roll-up carries it."""

    def keep(node):
        if not _row_has_figures(node["figures"]):
            return None
        return {
            **node,
            "children": [k for k in (keep(ch) for ch in node["children"]) if k],
        }

    types = []
    for ty in tree["types"]:
        codes = [k for k in (keep(n) for n in ty["codes"]) if k]
        un = ty["uncoded"]
        if not codes and not _row_has_figures(ty["figures"]) and not un["lines"]:
            continue
        types.append({**ty, "codes": codes})
    return {**tree, "types": types, "hide_zero": True}


# The schedule-of-values kinds that carry the estimate's markups.
_MARKUP_SOV_KINDS = ("general_conditions", "insurance", "fee", "bond")


def _markup_billed(db: Session, job_id: int, on: Optional[date]) -> Decimal:
    """What the job's approved pay applications dated on or before `on` (all
    of them when None) billed on markup lines with no cost code: each
    period's amount plus what the latest of them holds as stored."""
    from app.models.pay_applications import PayApplication, PayApplicationLine
    from app.models.jobs import SovLine

    q = (
        db.query(PayApplication.application_no, PayApplicationLine)
        .join(
            PayApplicationLine,
            PayApplicationLine.pay_application_id == PayApplication.id,
        )
        .join(SovLine, PayApplicationLine.sov_line_id == SovLine.id)
        .filter(
            PayApplication.job_id == job_id,
            PayApplication.status == "approved",
            SovLine.kind.in_(_MARKUP_SOV_KINDS),
            SovLine.cost_code_id.is_(None),
        )
    )
    if on is not None:
        q = q.filter(PayApplication.date <= on)
    total = Decimal("0")
    latest: dict = {}  # sov line → (application_no, stored)
    for no, ln in q:
        total += Decimal(str(ln.this_period or 0))
        if ln.sov_line_id not in latest or no > latest[ln.sov_line_id][0]:
            latest[ln.sov_line_id] = (no, Decimal(str(ln.stored or 0)))
    return _q(total + sum((v[1] for v in latest.values()), Decimal("0")))


def _spread_markup_revenue(
    db: Session, job_id: int, budgets, sections: dict, section_of, start, end
) -> None:
    """Move the revenue billed on the markup lines (no cost code, so posted
    under Unassigned) onto the sections the budget spread the markups over.
    Each section takes its budgeted markup in step with its own billing (its
    budgeted markup × its actual revenue ÷ its budgeted revenue before
    markup), scaled so the sections take exactly what was billed: a section
    billed in full reads its budgeted revenue, markups and all."""
    from app.models.estimates import Estimate

    estimate_ids = {b.estimate_id for b in budgets if b.source == "estimate"}
    estimate_ids.discard(None)
    unassigned = sections.get(None)
    if not estimate_ids or unassigned is None:
        return
    billed = _markup_billed(db, job_id, end)
    if start is not None:
        billed -= _markup_billed(db, job_id, start - timedelta(days=1))
    if not billed:
        return
    markup: dict = {}  # section → its budgeted markup
    for est in db.query(Estimate).filter(Estimate.id.in_(estimate_ids)):
        for (code_id, _t), share in estimate_markup_shares(est).items():
            sid = section_of(code_id)
            markup[sid] = markup.get(sid, Decimal("0")) + share
    markup = {
        sid: m for sid, m in markup.items() if m and sid is not None and sid in sections
    }
    if not markup:
        return
    weights = {}
    for sid, m in markup.items():
        f = sections[sid]
        base = f["est_revenue"] - m
        weights[sid] = m * f["act_revenue"] / base if base else Decimal("0")
    if not sum(weights.values(), Decimal("0")):
        weights = dict(markup)  # nothing billed on the work yet: the budget's split
    weight_total = sum(weights.values(), Decimal("0"))
    if not weight_total:
        return
    order = [sid for sid in weights if weights[sid]]
    assigned = Decimal("0")
    for n, sid in enumerate(order):
        if n == len(order) - 1:
            part = billed - assigned
        else:
            part = _q(billed * weights[sid] / weight_total)
            assigned += part
        sections[sid]["act_revenue"] += part
    unassigned["act_revenue"] -= billed


# The section row for what has no cost code. The cost tree above it calls
# its own row "Revenue with no cost code"; this one carries cost as well as
# revenue, so it is "No cost code": one phrase for the one thing, where the
# two tables on the page said "Unassigned" and "Revenue with no cost code".
NO_COST_CODE = "No cost code"


def _revenue_sections(sections: dict, code_by_id: dict) -> list[dict]:
    """The cost tree's revenue by section: each section's budgeted cost,
    actual cost, budgeted and actual revenue, in code order, the No cost
    code row (markup lines, a whole-job budget) last."""
    out = []
    for sid, f in sections.items():
        if not any(f.values()):
            continue
        code = code_by_id.get(sid)
        out.append(
            {
                "cost_code_id": sid,
                "code": code.code if code else "",
                "name": code.name if code else NO_COST_CODE,
                "label": code.label if code else NO_COST_CODE,
                "budget": float(_q(f["budget"])),
                "actual": float(_q(f["actual"])),
                "est_revenue": float(_q(f["est_revenue"])),
                "act_revenue": float(_q(f["act_revenue"])),
                "revenue_diff": float(_q(f["act_revenue"] - f["est_revenue"])),
                "gross_profit": float(_q(f["act_revenue"] - f["actual"])),
            }
        )
    out.sort(key=lambda r: (r["cost_code_id"] is None, r["code"], r["name"]))
    return out


def _contract_float(db: Session, job: Job, end_date, construction: bool):
    """The job's contract sum for a report: a contractor's as it stood on the
    report's end date (change orders approved later out, those voided since
    back in); otherwise, and with no end date, today's."""
    if construction and end_date is not None and job.contract_amount is not None:
        from app.services.job_reports import contract_on

        return float(contract_on(db, job, end_date)) or None
    return float(job.contract_amount) if job.contract_amount else None


def budget_vs_actual_all_jobs(
    db: Session,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    customer_id: Optional[int] = None,
    include_inactive: bool = False,
) -> list[dict]:
    """One row per job with the headline figures, for the report card. Cost
    and revenue are the job's own (the WIP adjusting entry is left out, as in
    the cost tree); a contractor's budgets and commitments read as of
    `end_date` (the change orders in effect by then, Commitment Status's
    remaining that day)."""
    from app.services.jobs_service import committed_cost, job_profitability

    q = db.query(Job)
    if not include_inactive:
        q = q.filter(Job.is_active.is_(True))
    if customer_id:
        q = q.filter(Job.customer_id == customer_id)
    jobs = q.all()
    prof = {
        r["job_id"]: r
        for r in job_profitability(
            db, start_date, end_date, include_no_job=False, include_wip=False
        )
    }
    construction = _is_construction(db)
    job_ids = [j.id for j in jobs]
    if construction and end_date is not None:
        committed: dict = {}
        for ln in commitment_lines(db, job_ids, end_date):
            committed[ln["job_id"]] = committed.get(ln["job_id"], 0) + ln["remaining"]
    else:
        committed = committed_cost(db)
    budgets = budget_rows(db, job_ids, end_date if construction else None)
    bsum: dict[int, dict] = {}
    for b in budgets:
        f = bsum.setdefault(b.job_id, _blank())
        if b.source == "change":
            f["changes"] += Decimal(str(b.amount))
        else:
            f["original"] += Decimal(str(b.amount))
        f["est_revenue"] += Decimal(str(b.revenue_amount or 0))
    out = []
    for j in sorted(
        jobs,
        key=lambda x: (x.customer.name.lower() if x.customer else "", x.name.lower()),
    ):
        f = bsum.get(j.id, _blank())
        p = prof.get(j.id, {})
        f["actual"] = Decimal(str(p.get("total_costs", 0)))
        f["act_revenue"] = Decimal(str(p.get("income", 0)))
        f["committed"] = Decimal(str(committed.get(j.id, 0)))
        fin = _finish(f, deducts=construction)
        if construction:
            fin = projected_with_budget(db, j.id, fin, start_date, end_date)
        fin.update(
            {
                "job_id": j.id,
                "job_name": j.name,
                "customer_name": j.customer.name if j.customer else "",
                "status": j.status,
                "contract_amount": _contract_float(db, j, end_date, construction),
            }
        )
        out.append(fin)
    return out
