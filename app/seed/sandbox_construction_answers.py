"""The construction developer sandbox's expected answers (#1897): what an
outside program that reads those books should arrive at.

As app/seed/sandbox_answers.py does for the first sandbox: expected() works
every figure out from the plan in sandbox_construction.py and reads nothing
from the app; app_figures() asks the app's own endpoints for the same
figures; check() holds the two against each other, and a figure they do not
agree on that KNOWN_DIFFERENCES does not list stops the build.

scripts/build_sandbox.py --kind construction writes the answers; the copy in
docs/sandbox/ is held to a fresh build by tests/test_sandbox_construction_1897.py.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.seed import sandbox_construction as books
from app.seed.sandbox_answers import (
    SandboxMismatch,
    _flat,
    _number,
    _said,
    _table,
    as_json,
)
from app.seed.sandbox_books import ZERO, cents

__all__ = ["KNOWN_DIFFERENCES", "as_json", "as_markdown", "check", "expected"]

AS_OF = books.YEAR_END

# ---------------------------------------------------------------------------
# From the plan alone
# ---------------------------------------------------------------------------


def _pct(amount: Decimal, pct: Decimal) -> Decimal:
    return cents(amount * pct / 100)


def _bucket(dated: date) -> str:
    """The aging column an open document dated ``dated`` is in on AS_OF: by
    the days since its own date."""
    days = (AS_OF - dated).days
    if days <= 30:
        return "current"
    if days <= 60:
        return "over_30"
    return "over_60" if days <= 90 else "over_90"


def _aged(open_documents) -> dict:
    """{name: its aging row} for (name, document date, amount still open)."""
    rows: dict[str, dict] = {}
    for name, dated, amount in open_documents:
        row = rows.setdefault(
            name, dict.fromkeys(("current", "over_30", "over_60", "over_90"), ZERO)
        )
        row[_bucket(dated)] += amount
    for row in rows.values():
        row["total"] = sum(row.values(), ZERO)
    return dict(sorted(rows.items()))


def _applications() -> dict:
    """Each pay application's figures, in order: an application counts what
    the ones before it completed and held."""
    out, before, held_before, due_before = {}, ZERO, ZERO, ZERO
    scheduled = sum((value for *_line, value in books.SCHEDULE), ZERO)
    for number, a in enumerate(books.APPLICATIONS, 1):
        approved_by_then = sum(
            (c.price for c in books.CHANGES if c.approved and c.approved <= a.day),
            ZERO,
        )
        to_date = before + a.completed
        held = _pct(to_date, books.RETAINAGE_PCT)
        earned = to_date - held
        out[f"application_{number}"] = {
            "status": "approved" if a.approved else "draft",
            "date": a.day.isoformat(),
            "scheduled_total": scheduled + approved_by_then,
            "previous_total": before,
            "this_period_total": a.completed,
            "completed_to_date": to_date,
            "retainage_to_date": held,
            "retainage_this_period": held - held_before,
            "total_earned_less_retainage": earned,
            "previous_applications": due_before,
            "net_due": earned - due_before,
            "balance_to_finish_total": scheduled + approved_by_then - to_date,
        }
        before, held_before, due_before = to_date, held, earned
    return out


def _library() -> dict:
    approved = [c for c in books.CHANGES if c.approved]
    pending = [c for c in books.CHANGES if not c.approved]
    changes = sum((c.price for c in approved), ZERO)
    billed = sum((a.completed for a in books.APPLICATIONS if a.approved), ZERO)
    cost = (
        sum((c.billed_total for c in books.COMMITMENTS), ZERO)
        + books.LAPSED_BILL[4]
        + books.labor_cost(books.LIBRARY)
    )
    budget = sum(books.BUDGET.values(), ZERO)
    return {
        "contract_type": "lump_sum",
        "original_contract_sum": books.LIBRARY_SUM,
        "approved_change_orders": changes,
        "contract_sum_to_date": books.LIBRARY_SUM + changes,
        "pending_change_orders": {
            "count": len(pending),
            "cost": sum((c.cost for c in pending), ZERO),
            "price": sum((c.price for c in pending), ZERO),
            "contract_if_all_approved": books.LIBRARY_SUM
            + changes
            + sum((c.price for c in pending), ZERO),
        },
        "billed_to_date": billed,
        "retainage_held": _pct(billed, books.RETAINAGE_PCT),
        "cost_to_date": cost,
        "fee": ZERO,
        "budget": {
            "original": budget,
            "approved_changes": sum((c.cost for c in approved), ZERO),
            "revised": budget + sum((c.cost for c in approved), ZERO),
            # what the commitments have still to bill
            "committed_open": sum(
                (c.total - c.billed_total for c in books.COMMITMENTS), ZERO
            ),
            "actual": cost,
        },
        "profitability": {
            "income": billed,
            "total_costs": cost,
            "gross_profit": billed - cost,
        },
    }


def _clinic() -> dict:
    cost = books.CLINIC_BILLED_COSTS
    fee = _pct(cost, books.CLINIC_FEE_PCT)
    return {
        "contract_type": "cost_plus",
        "original_contract_sum": None,
        "approved_change_orders": ZERO,
        "contract_sum_to_date": None,
        "pending_change_orders": {
            "count": 0,
            "cost": ZERO,
            "price": ZERO,
            "contract_if_all_approved": None,
        },
        "billed_to_date": cost + fee,
        "retainage_held": ZERO,
        "cost_to_date": cost,
        "fee": fee,
        "budget": {
            "original": ZERO,
            "approved_changes": ZERO,
            "revised": ZERO,
            "committed_open": ZERO,
            "actual": cost,
        },
        "profitability": {
            "income": cost + fee,
            "total_costs": cost,
            "gross_profit": fee,
        },
    }


def _commitments() -> dict:
    names = {v.key: v.name for v in books.VENDORS}
    return {
        names[c.vendor]: {
            "kind": c.kind,
            "status": "partial",
            "total": c.total,
            "billed": c.billed_total,
            "remaining": c.total - c.billed_total,
            "retainage_held": c.retainage_held,
        }
        for c in books.COMMITMENTS
    }


def _certified() -> dict:
    """Each certified payroll week on the library addition: the hours there,
    at the determination's wage, overtime at one and a half times it, and
    the fringes paid as cash at straight time for every hour."""
    start, end, _payday = books.PAY_PERIOD
    rate = {p.key: p.pay_rate for p in books.PEOPLE}
    paid = dict.fromkeys(rate, ZERO)  # the pay period's gross, for all work
    weeks: dict[date, dict] = {}
    for h in books.TIME:
        person = next(p for p in books.PEOPLE if p.key == h.person)
        if not h.prevailing:
            paid[h.person] += cents(h.regular * rate[h.person])
            continue
        wage, fringe = books.WAGES[person.classification]
        overtime_wage = cents(wage * books.OVERTIME_AT)
        gross = (
            cents(h.regular * wage)
            + cents(h.overtime * overtime_wage)
            + cents((h.regular + h.overtime) * fringe)
        )
        paid[h.person] += gross
        ending = h.day + timedelta(days=(5 - h.day.weekday()) % 7)
        line = weeks.setdefault(ending, {}).setdefault(
            person.listed,
            {
                "classification": person.classification,
                "straight_time_hours": ZERO,
                "overtime_hours": ZERO,
                "straight_time_rate": wage,
                "overtime_rate": overtime_wage,
                "cash_fringe_an_hour": fringe,
                "gross_on_this_project": ZERO,
            },
        )
        line["straight_time_hours"] += h.regular
        line["overtime_hours"] += h.overtime
        line["gross_on_this_project"] += gross
    listed = {p.listed: p.key for p in books.PEOPLE}
    out = {}
    for ending in sorted(weeks):
        lines = dict(sorted(weeks[ending].items()))
        for name, line in lines.items():
            line["gross_for_all_work_in_the_pay_period"] = paid[listed[name]]
        weeks_after_first = (ending - books.FIRST_WEEK_ENDING).days // 7
        out[ending.isoformat()] = {
            "payroll_number": 1 + weeks_after_first,
            "lines": lines,
            "total_gross_on_this_project": sum(
                (line["gross_on_this_project"] for line in lines.values()), ZERO
            ),
        }
    return {
        "pay_period": {
            "start": start.isoformat(),
            "end": end.isoformat(),
        },
        "weeks": out,
    }


def expected() -> dict:
    """Every figure, from the plan alone."""
    names = {v.key: v.name for v in books.VENDORS}
    first = books.APPLICATIONS[0]
    first_due = first.completed - _pct(first.completed, books.RETAINAGE_PCT)
    open_bills = [
        (names[c.vendor], c.billed_on, c.billed_total - c.retainage_held)
        for c in books.COMMITMENTS
        if not c.paid
    ]
    open_bills.append(
        (names[books.LAPSED_BILL[0]], books.LAPSED_BILL[1], books.LAPSED_BILL[4])
    )
    kind, amount, through, received, _signed_by = books.WAIVER
    return {
        "jobs": {books.LIBRARY: _library(), books.CLINIC: _clinic()},
        "pay_applications": _applications(),
        "commitments": _commitments(),
        "receivables_aging": _aged(
            [(books.LIBRARY_OWNER, first.day, first_due - books.OWNER_PAID[1])]
        ),
        "payables_aging": _aged(open_bills),
        "retainage_payable": sum((c.retainage_held for c in books.COMMITMENTS), ZERO),
        "subcontractors": {
            v.name: {
                "w9_on_file": v.w9,
                "insured_until": v.insured_until.isoformat(),
                "insurance_lapsed_by_the_years_end": v.insured_until < AS_OF,
            }
            for v in books.VENDORS
            if v.sub
        },
        "lien_waivers_received": {
            names[books.SUBCONTRACT.vendor]: {
                "kind": kind,
                "amount": amount,
                "through": through.isoformat(),
                "received": received.isoformat(),
            }
        },
        "certified_payroll": _certified(),
        "estimate": {
            "customer": books.STOREFRONT_OWNER,
            "status": "pending",
            "cost": sum(
                (cents(q * unit) for *_line, q, unit, _markup in books.ESTIMATE_LINES),
                ZERO,
            ),
            "total": sum(
                (
                    cents(cents(q * unit) * (100 + markup) / 100)
                    for *_line, q, unit, markup in books.ESTIMATE_LINES
                ),
                ZERO,
            ),
        },
    }


# ---------------------------------------------------------------------------
# The app's own figures, from the endpoints a program would call
# ---------------------------------------------------------------------------


def _job_figures(db, job, profit: dict, budget: dict) -> dict:
    from app.routes.change_orders import pending_summary
    from app.routes.jobs import get_contract
    from app.seed.sandbox_books import call

    contract = call(get_contract, db, job_id=job.id).contract
    pending = call(pending_summary, db, job_id=job.id)
    return {
        "contract_type": contract.contract_type,
        "original_contract_sum": contract.original_contract_amount,
        "approved_change_orders": contract.changes,
        "contract_sum_to_date": contract.contract_amount,
        "pending_change_orders": {
            "count": pending["count"],
            "cost": pending["cost"],
            "price": pending["price"],
            "contract_if_all_approved": pending["contract_if_all_approved"],
        },
        "billed_to_date": contract.billed_to_date,
        "retainage_held": contract.retainage["outstanding"],
        "cost_to_date": contract.cost_to_date,
        "fee": contract.fee,
        "budget": {
            "original": budget["original"],
            "approved_changes": budget["changes"],
            "revised": budget["revised"],
            "committed_open": budget["committed"],
            "actual": budget["actual"],
        },
        "profitability": {
            "income": profit["income"],
            "total_costs": profit["total_costs"],
            "gross_profit": profit["gross_profit"],
        },
    }


def _aging_rows(report: dict, name_key: str) -> dict:
    return {
        row[name_key]: {
            column: row[column]
            for column in ("current", "over_30", "over_60", "over_90", "total")
        }
        for row in report["items"]
    }


def _week(report: dict) -> dict:
    return {
        "payroll_number": report["payroll_number"],
        "lines": {
            line["name"]: {
                "classification": line["classification"],
                "straight_time_hours": line["total_st"],
                "overtime_hours": line["total_ot"],
                "straight_time_rate": line["rate_st"],
                "overtime_rate": line["rate_ot"],
                "cash_fringe_an_hour": line["cash_fringe"],
                "gross_on_this_project": line["gross_project"],
                "gross_for_all_work_in_the_pay_period": line["money"]["gross_all_work"],
            }
            for line in report["lines"]
        },
        "total_gross_on_this_project": report["total_gross_project"],
    }


def app_figures(db) -> dict:
    """The same figures as the app's endpoints answer them, in the shape of
    expected()."""
    from app.models.jobs import Job
    from app.routes.certified_payroll import get_job as certified_job
    from app.routes.certified_payroll import get_report
    from app.routes.estimates import get_estimate, list_estimates
    from app.routes.incoming_lien_waivers import list_incoming_lien_waivers
    from app.routes.jobs import jobs_budget_vs_actual, jobs_profitability
    from app.routes.pay_applications import list_pay_applications
    from app.routes.purchase_orders import commitment_pay_app, list_pos
    from app.routes.reports.payables_tax import ap_aging
    from app.routes.reports.receivables import ar_aging
    from app.routes.vendors import list_vendors
    from app.seed.sandbox_books import call

    jobs = {job.name: job for job in db.query(Job).order_by(Job.id)}
    library = jobs[books.LIBRARY]
    profit = {
        row["job_id"]: row for row in call(jobs_profitability, db, end_date=AS_OF)
    }
    budget = {
        row["job_id"]: row for row in call(jobs_budget_vs_actual, db, end_date=AS_OF)
    }
    applications = {}
    for a in call(list_pay_applications, db, job_id=library.id):
        totals = a.totals
        applications[f"application_{a.application_no}"] = {
            "status": a.status,
            "date": a.date.isoformat(),
            **{
                key: totals[key]
                for key in (
                    "scheduled_total",
                    "previous_total",
                    "this_period_total",
                    "completed_to_date",
                    "retainage_to_date",
                    "retainage_this_period",
                    "total_earned_less_retainage",
                    "previous_applications",
                    "net_due",
                    "balance_to_finish_total",
                )
            },
        }
    commitments, retainage_payable = {}, ZERO
    for po in sorted(call(list_pos, db), key=lambda po: po.id):
        billing = call(commitment_pay_app, db, po_id=po.id)
        commitments[po.vendor_name] = {
            "kind": po.commitment_type,
            "status": po.status,
            "total": billing["scheduled_total"],
            "billed": billing["billed_total"],
            "remaining": sum(line["remaining"] for line in billing["lines"]),
            "retainage_held": billing["retainage_outstanding"],
        }
        retainage_payable += Decimal(str(billing["retainage_outstanding"]))
    vendors = call(list_vendors, db)
    (listed,) = call(list_estimates, db)
    estimate = call(get_estimate, db, estimate_id=listed.id)
    weeks = call(certified_job, db, job_id=library.id)["weeks"]
    return {
        "jobs": {
            name: _job_figures(db, job, profit[job.id], budget[job.id])
            for name, job in jobs.items()
        },
        "pay_applications": applications,
        "commitments": commitments,
        "receivables_aging": _aging_rows(
            call(ar_aging, db, as_of_date=AS_OF), "customer_name"
        ),
        "payables_aging": _aging_rows(
            call(ap_aging, db, as_of_date=AS_OF), "vendor_name"
        ),
        "retainage_payable": retainage_payable,
        "subcontractors": {
            v.name: {
                "w9_on_file": v.w9_on_file,
                "insured_until": v.coi_expires.isoformat(),
                "insurance_lapsed_by_the_years_end": v.coi_expires < AS_OF,
            }
            for v in vendors
            if v.vendor_type == "sub"
        },
        "lien_waivers_received": {
            w.vendor_name: {
                "kind": w.waiver_type,
                "amount": w.amount,
                "through": w.through_date.isoformat(),
                "received": w.received_date.isoformat(),
            }
            for w in call(list_incoming_lien_waivers, db)
        },
        "certified_payroll": {
            "pay_period": {
                "start": books.PAY_PERIOD[0].isoformat(),
                "end": books.PAY_PERIOD[1].isoformat(),
            },
            "weeks": {
                w["week_ending"]: _week(
                    call(
                        get_report, db, job_id=library.id, week_ending=w["week_ending"]
                    )
                )
                for w in sorted(weeks, key=lambda w: w["week_ending"])
            },
        },
        "estimate": {
            "customer": estimate.customer_name,
            "status": estimate.status,
            "cost": estimate.totals.cost_total,
            "total": estimate.total,
        },
    }


# ---------------------------------------------------------------------------
# One against the other
# ---------------------------------------------------------------------------

# Where the app's figure is not the expected one, and why; as in
# sandbox_answers.py. None today.
KNOWN_DIFFERENCES = ()

# what only the app can add to: a job, an application, a vendor, a week
_LISTS = (
    "jobs",
    "pay_applications",
    "commitments",
    "receivables_aging",
    "payables_aging",
    "subcontractors",
    "lien_waivers_received",
    "certified_payroll.weeks",
)


def _plain(value):
    """An enum's value, where the app answers with one."""
    return getattr(value, "value", value)


def _same(want, got) -> bool:
    got = _plain(got)
    if want is None or got is None or isinstance(want, (bool, str)):
        return want == got
    return _number(want) == _number(got)


def differences(want: dict, got: dict) -> list[dict]:
    """Every expected figure the app has otherwise, or does not have, and
    every job, application, commitment, aging row, subcontractor, waiver or
    certified week only the app has."""
    app = _flat(got)
    missing = object()
    out = [
        {"figure": path, "expected": value, "slowbooks_pro": _plain(app.get(path))}
        for path, value in _flat(want).items()
        if not _same(value, app.get(path, missing))
    ]
    for name in _LISTS:
        mine, theirs = want, got
        for part in name.split("."):
            mine, theirs = mine[part], theirs[part]
        out += [
            {"figure": f"{name}.{key}", "expected": None, "slowbooks_pro": "present"}
            for key in sorted(theirs.keys() - mine.keys())
        ]
    return out


def check(db) -> dict:
    """The answers for the construction sandbox in ``db``, after holding the
    app's own figures to them. Raises SandboxMismatch for a difference that
    is not in KNOWN_DIFFERENCES, or one listed there that is no longer so."""
    want = expected()
    found = differences(want, app_figures(db))
    why = {path: text for paths, text in KNOWN_DIFFERENCES for path in paths}
    new = [d for d in found if d["figure"] not in why]
    gone = why.keys() - {d["figure"] for d in found}
    if new or gone:
        lines = [
            f"{d['figure']}: expected {d['expected']}, "
            f"SlowBooks Pro has {d['slowbooks_pro']}"
            for d in new
        ]
        lines += [f"{path}: listed as a difference, and is none" for path in gone]
        raise SandboxMismatch("\n".join(sorted(lines)))
    return {
        "sandbox": books.SANDBOX_VERSION,
        "as_of": AS_OF.isoformat(),
        "about": "What a program should arrive at from the construction "
        "developer sandbox's books, as of the date above. Made-up company, "
        "owners, vendors and people. Money is in dollars, as text. Written "
        "by scripts/build_sandbox.py --kind construction; docs/sandbox.md "
        "explains it.",
        "cases": _cases(want),
        "expected": want,
        "differences": [{**d, "why": why[d["figure"]]} for d in found],
    }


# ---------------------------------------------------------------------------
# The cases, and the two files
# ---------------------------------------------------------------------------


def _cases(want: dict) -> list[dict]:
    """Each case, and the figures in `expected` it turns on."""
    flat = _flat(want)
    out = []

    def case(who, text, *paths):
        out.append(
            {"who": who, "case": text, "figures": {path: flat[path] for path in paths}}
        )

    library, clinic = f"jobs.{books.LIBRARY}", f"jobs.{books.CLINIC}"
    case(
        books.LIBRARY,
        "A lump sum with a schedule of values and 10% retainage. One change "
        "order is approved and is in the contract sum; one is pending and is "
        "not.",
        f"{library}.original_contract_sum",
        f"{library}.approved_change_orders",
        f"{library}.contract_sum_to_date",
        f"{library}.pending_change_orders.price",
        f"{library}.pending_change_orders.contract_if_all_approved",
    )
    case(
        "Pay applications",
        "The first is approved and invoiced: what it completed is billed to "
        "date and its retainage is held. The second is a draft: it counts "
        "the first as previous work, bills the approved change order's line, "
        "and moves no figure of the job until it is approved.",
        "pay_applications.application_1.net_due",
        "pay_applications.application_2.previous_total",
        "pay_applications.application_2.net_due",
        f"{library}.billed_to_date",
        f"{library}.retainage_held",
    )
    case(
        "Cost to date",
        "The library addition's cost is what was billed against the "
        "subcontract and the purchase order, the bill with no commitment "
        "behind it, and the hours at each employee's own rate. A draft pay "
        "application and a pending change order add nothing.",
        f"{library}.cost_to_date",
        f"{library}.budget.revised",
        f"{library}.budget.committed_open",
        f"{library}.profitability.gross_profit",
    )
    case(
        books.CLINIC,
        "Cost-plus with a 10% fee and no contract sum: the owner was billed "
        "the costs and the fee on them, and paid.",
        f"{clinic}.cost_to_date",
        f"{clinic}.fee",
        f"{clinic}.billed_to_date",
        f"{clinic}.profitability.gross_profit",
    )
    for c in books.COMMITMENTS:
        name = next(v.name for v in books.VENDORS if v.key == c.vendor)
        case(
            name,
            (
                "A subcontract billed in part, with 10% held from the bill "
                "until the work is accepted."
                if c.kind == "subcontract"
                else "A purchase order billed in part: one line partly, the "
                "other not at all."
            ),
            f"commitments.{name}.total",
            f"commitments.{name}.billed",
            f"commitments.{name}.remaining",
            f"commitments.{name}.retainage_held",
        )
    case(
        "Aging",
        "Open documents are aged by the days since their own date. The owner "
        "paid part of the first pay application's invoice; retainage is not "
        "in the receivable until it is released. The subcontractor's bill "
        "was paid less its retainage, which is not in the payable either.",
        f"receivables_aging.{books.LIBRARY_OWNER}.over_90",
        *(f"payables_aging.{name}.total" for name in want["payables_aging"]),
        "retainage_payable",
    )
    for v in books.VENDORS:
        if v.sub:
            base = f"subcontractors.{v.name}"
            case(
                v.name,
                v.case,
                f"{base}.w9_on_file",
                f"{base}.insured_until",
                f"{base}.insurance_lapsed_by_the_years_end",
            )
    for p in books.PEOPLE:
        base = f"certified_payroll.weeks.{books.WEEK_ENDING.isoformat()}"
        line = f"{base}.lines.{p.listed}"
        case(
            p.name,
            p.case,
            f"{line}.straight_time_hours",
            f"{line}.overtime_hours",
            f"{line}.gross_on_this_project",
            f"{line}.gross_for_all_work_in_the_pay_period",
        )
    case(
        books.STOREFRONT_OWNER,
        "An estimate priced line by line from cost and markup, not accepted: "
        "it is no job, no contract and no budget yet.",
        "estimate.status",
        "estimate.cost",
        "estimate.total",
    )
    return out


def _money_rows(rows: dict, columns) -> list[tuple]:
    return [
        (name, *(_said(row[key]) for key, _label in columns))
        for name, row in rows.items()
    ]


JOB_LINES = (
    ("original_contract_sum", "Original contract sum"),
    ("approved_change_orders", "Approved change orders"),
    ("contract_sum_to_date", "Contract sum to date"),
    ("pending_change_orders.price", "Pending change orders, proposed price"),
    ("billed_to_date", "Billed to date"),
    ("retainage_held", "Retainage held by the owner"),
    ("cost_to_date", "Cost to date"),
    ("fee", "Fee on cost"),
    ("budget.original", "Budget, original"),
    ("budget.approved_changes", "Budget, approved changes"),
    ("budget.revised", "Budget, revised"),
    ("budget.committed_open", "Committed and not yet billed"),
    ("profitability.income", "Income"),
    ("profitability.total_costs", "Costs"),
    ("profitability.gross_profit", "Gross profit"),
)
APPLICATION_LINES = (
    ("status", "Status"),
    ("date", "Date"),
    ("scheduled_total", "Scheduled value"),
    ("previous_total", "From previous applications"),
    ("this_period_total", "This period"),
    ("completed_to_date", "Completed to date"),
    ("retainage_to_date", "Retainage to date"),
    ("retainage_this_period", "Retainage this period"),
    ("total_earned_less_retainage", "Earned less retainage"),
    ("previous_applications", "Less previous applications"),
    ("net_due", "Net due"),
    ("balance_to_finish_total", "Balance to finish"),
)
AGING_COLUMNS = (
    ("current", "Current"),
    ("over_30", "31 to 60 days"),
    ("over_60", "61 to 90 days"),
    ("over_90", "Over 90 days"),
    ("total", "Total"),
)
COMMITMENT_COLUMNS = (
    ("total", "Total"),
    ("billed", "Billed"),
    ("remaining", "Remaining"),
    ("retainage_held", "Retainage held"),
)
WEEK_LINES = (
    ("classification", "Classification"),
    ("straight_time_hours", "Straight-time hours"),
    ("overtime_hours", "Overtime hours"),
    ("straight_time_rate", "Straight-time rate"),
    ("overtime_rate", "Overtime rate"),
    ("cash_fringe_an_hour", "Fringes paid as cash, an hour"),
    ("gross_on_this_project", "Gross on this project"),
    ("gross_for_all_work_in_the_pay_period", "Gross for all work, the pay period"),
)


def _words(value) -> str:
    return value if isinstance(value, str) else _said(value)


def as_markdown(answers: dict) -> str:
    """The same answers as tables, for reading."""
    want = answers["expected"]
    out = [
        "# Construction developer sandbox: expected answers as of "
        f"{AS_OF:%B} {AS_OF.day}, {AS_OF.year}",
        "",
        "Written by `scripts/build_sandbox.py --kind construction` with "
        "`construction-expected-answers.json`; do not edit either by hand. "
        "[About the sandbox](../sandbox.md).",
        "",
        "## Where SlowBooks Pro's own figure differs",
        "",
    ]
    if answers["differences"]:
        out += [
            "The tables below have the expected figure. For these, SlowBooks Pro "
            "answers another, and a program that copies it will be off by the "
            "same amount.",
            "",
        ]
        out += _table(
            ("Figure", "Expected", "SlowBooks Pro"),
            [
                (f"`{d['figure']}`", _words(d["expected"]), _words(d["slowbooks_pro"]))
                for d in answers["differences"]
            ],
        )
        for reason in dict.fromkeys(d["why"] for d in answers["differences"]):
            out.append(f"- {reason}")
        out.append("")
    else:
        out += ["Nowhere.", ""]
    out += ["## Cases", ""]
    for c in answers["cases"]:
        out.append(f"- **{c['who']}.** {c['case']}")
        out += [f"  - `{path}`: {_words(v)}" for path, v in c["figures"].items()]
    out += ["", "## Jobs", ""]
    jobs = {name: _flat(job) for name, job in want["jobs"].items()}
    out += _table(
        ("Figure", *jobs),
        [
            (label, *(_words(job[key]) for job in jobs.values()))
            for key, label in JOB_LINES
        ],
    )
    out += [f"## Pay applications, {books.LIBRARY}", ""]
    applications = want["pay_applications"]
    out += _table(
        ("Figure", *(f"Application {n}" for n in range(1, len(applications) + 1))),
        [
            (label, *(_words(a[key]) for a in applications.values()))
            for key, label in APPLICATION_LINES
        ],
    )
    out += ["## Subcontracts and purchase orders", ""]
    out += _table(
        ("Vendor", *(label for _key, label in COMMITMENT_COLUMNS)),
        _money_rows(want["commitments"], COMMITMENT_COLUMNS),
    )
    for key, title, who in (
        ("receivables_aging", "Receivables aging", "Customer"),
        ("payables_aging", "Payables aging", "Vendor"),
    ):
        out += [f"## {title}", ""]
        out += _table(
            (who, *(label for _key, label in AGING_COLUMNS)),
            _money_rows(want[key], AGING_COLUMNS),
        )
    out += [
        f"Retainage held from subcontractors: {_said(want['retainage_payable'])}.",
        "",
        "## Subcontractors",
        "",
    ]
    out += _table(
        ("Subcontractor", "W-9 on file", "Insured until", "Lapsed by the year's end"),
        [
            (name, *(_words(v) for v in row.values()))
            for name, row in want["subcontractors"].items()
        ],
    )
    out += ["## Lien waivers received", ""]
    out += _table(
        ("From", "Kind", "Amount", "Through", "Received"),
        [
            (name, *(_words(v) for v in row.values()))
            for name, row in want["lien_waivers_received"].items()
        ],
    )
    certified = want["certified_payroll"]
    for ending, week in certified["weeks"].items():
        out += [
            f"## Certified payroll, week ending {ending}",
            "",
            f"Payroll number {week['payroll_number']}, {books.LIBRARY}. The pay "
            f"period is {certified['pay_period']['start']} to "
            f"{certified['pay_period']['end']}.",
            "",
        ]
        out += _table(
            ("Line", *week["lines"]),
            [
                (label, *(_words(line[key]) for line in week["lines"].values()))
                for key, label in WEEK_LINES
            ],
        )
        out += [
            "Gross on this project, all lines: "
            f"{_said(week['total_gross_on_this_project'])}.",
            "",
        ]
    estimate = want["estimate"]
    out += [
        "## The estimate",
        "",
        f"For {estimate['customer']}, {estimate['status']}: cost "
        f"{_said(estimate['cost'])}, price {_said(estimate['total'])}.",
    ]
    return "\n".join(out).rstrip() + "\n"
