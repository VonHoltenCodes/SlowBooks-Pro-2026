"""The payroll register (#1690): what the processed pay runs of a range of
pay dates paid, by employee, by pay run and paycheck by paycheck, with a
column for each earnings type that was paid in the range and none for one
that was not. What was taxed and not paid in cash (#1729) is in no gross, so its
columns stand last, after Net Pay, and only when there was any.

Read from the stubs as they were figured, so the register, the journal
entries and the stubs agree. Drafts and void runs are left out."""

import csv
import io
from collections import OrderedDict
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.payroll import PayRun, PayRunStatus, PayStub
from app.services import earnings_types as et
from app.services.accounting import _q
from app.services.csv_export import _csv_safe

ZERO = Decimal("0")

# (key, heading, the stub column it adds up); "wages" is the gross less the
# earnings types' lines, and stands before their columns
MONEY = [
    ("gross", "Gross Pay", "gross_pay"),
    ("federal_tax", "Federal Income Tax", "federal_tax"),
    ("ss_tax", "Social Security", "ss_tax"),
    ("medicare_tax", "Medicare", "medicare_tax"),
    ("state_tax", "State Income Tax", "state_tax"),
    ("state_other", "Other State and Local", "state_other_employee"),
    ("pretax_deductions", "Pre-Tax Deductions", "pretax_deductions"),
    ("posttax_deductions", "Post-Tax Deductions", "posttax_deductions"),
    ("garnishments", "Garnishments", "garnishments"),
    ("reimbursements", "Reimbursements", "reimbursements"),
    ("net", "Net Pay", "net_pay"),
]
VIEWS = ("employees", "runs", "paychecks")


def _blank(**who) -> dict:
    return {
        **who,
        "paychecks": 0,
        "hours": ZERO,
        "wages": ZERO,
        **{key: ZERO for key, _label, _col in MONEY},
        "earnings": {},
        "non_cash": {},
    }


def _add(row: dict, stub) -> None:
    row["paychecks"] += 1
    row["hours"] += Decimal(str(stub.hours or 0))
    for key, _label, column in MONEY:
        row[key] += Decimal(str(getattr(stub, column) or 0))
    row["wages"] += Decimal(str(stub.gross_pay or 0)) - et.total_of(stub)
    for type_id, paid in et.by_type([stub]).items():
        mine = row["earnings"].setdefault(type_id, {"hours": None, "amount": ZERO})
        if paid["hours"] is not None:
            mine["hours"] = (mine["hours"] or ZERO) + paid["hours"]
        mine["amount"] += paid["amount"]
    for key, taxed in et.non_cash_by_key([stub]).items():
        row["non_cash"][key] = row["non_cash"].get(key, ZERO) + taxed["amount"]


def _done(row: dict) -> dict:
    out = dict(row)
    for key in ("hours", "wages", *(k for k, _l, _c in MONEY)):
        out[key] = _q(row[key])
    out["earnings"] = [
        {
            "earnings_type_id": type_id,
            "hours": None if e["hours"] is None else _q(e["hours"]),
            "amount": _q(e["amount"]),
        }
        for type_id, e in row["earnings"].items()
    ]
    # on a row only when it has any
    taxed = out.pop("non_cash")
    if taxed:
        out["non_cash"] = [
            {"key": _key(key), "amount": _q(amount)} for key, amount in taxed.items()
        ]
    return out


def _key(key: tuple) -> str:
    """A type's or a benefit code's key as the page reads it: "benefit-3"."""
    return f"{key[0]}-{key[1]}"


def register(
    db: Session, start_date: date, end_date: date, employee_id: int | None = None
) -> dict:
    q = (
        db.query(PayStub)
        .join(PayRun, PayStub.pay_run_id == PayRun.id)
        .options(
            joinedload(PayStub.pay_run),
            joinedload(PayStub.employee),
            selectinload(PayStub.earnings),
            selectinload(PayStub.benefits),
        )
        .filter(PayRun.status == PayRunStatus.PROCESSED)
        .filter(PayRun.pay_date >= start_date, PayRun.pay_date <= end_date)
    )
    if employee_id is not None:
        q = q.filter(PayStub.employee_id == employee_id)

    def who(stub) -> str:
        return stub.employee.full_name if stub.employee else f"#{stub.employee_id}"

    stubs = sorted(
        q.all(), key=lambda s: (s.pay_run.pay_date, s.pay_run_id, who(s).lower(), s.id)
    )
    types = et.by_type(stubs)
    total = _blank()
    employees: OrderedDict[int, dict] = OrderedDict()
    runs: OrderedDict[int, dict] = OrderedDict()
    paychecks = []
    for s in stubs:
        run = {
            "pay_run_id": s.pay_run_id,
            "period_start": s.pay_run.period_start,
            "period_end": s.pay_run.period_end,
            "pay_date": s.pay_run.pay_date,
        }
        person = {"employee_id": s.employee_id, "employee_name": who(s)}
        check = _blank(pay_stub_id=s.id, **person, **run)
        for row in (
            total,
            employees.setdefault(s.employee_id, _blank(**person)),
            runs.setdefault(s.pay_run_id, _blank(**run)),
            check,
        ):
            _add(row, s)
        paychecks.append(_done(check))
    return {
        "start_date": start_date,
        "end_date": end_date,
        # the earnings types paid in the range, by name; empty when none was
        "earnings_types": [
            {
                "id": type_id,
                "name": t["name"],
                "has_hours": t["hours"] is not None,
            }
            for type_id, t in sorted(
                types.items(), key=lambda kv: kv[1]["name"].lower()
            )
        ],
        # what was taxed and not paid in cash in the range, by name (#1729)
        "non_cash": [
            {"key": _key(key), "name": t["name"]}
            for key, t in sorted(
                et.non_cash_by_key(stubs).items(),
                key=lambda kv: (kv[1]["name"].lower(), str(kv[0])),
            )
        ],
        "employees": [
            _done(r)
            for r in sorted(
                employees.values(), key=lambda r: r["employee_name"].lower()
            )
        ],
        "runs": [_done(r) for r in runs.values()],
        "paychecks": paychecks,
        "total": _done(total),
    }


def csv_text(data: dict, view: str) -> str:
    """One view of the register as a spreadsheet, a total row last."""
    lead = {
        "employees": [("Employee", "employee_name")],
        "runs": [
            ("Pay Date", "pay_date"),
            ("Period Start", "period_start"),
            ("Period End", "period_end"),
        ],
        "paychecks": [
            ("Pay Date", "pay_date"),
            ("Period Start", "period_start"),
            ("Period End", "period_end"),
            ("Employee", "employee_name"),
        ],
    }[view]
    types = data["earnings_types"]
    out = io.StringIO()
    w = csv.writer(out)
    head = [label for label, _k in lead] + ["Paychecks", "Hours", "Wages"]
    for t in types:
        if t["has_hours"]:
            head.append(f"{t['name']} Hours")
        head.append(t["name"])
    head += [label for _k, label, _c in MONEY]
    head += [f"{t['name']} (not paid in cash)" for t in data["non_cash"]]
    w.writerow([_csv_safe(h) for h in head])

    def cells(row: dict) -> list:
        paid = {e["earnings_type_id"]: e for e in row["earnings"]}
        mid = []
        for t in types:
            e = paid.get(t["id"])
            if t["has_hours"]:
                mid.append((e and e["hours"]) or Decimal("0.00"))
            mid.append(e["amount"] if e else Decimal("0.00"))
        taxed = {e["key"]: e["amount"] for e in row.get("non_cash", ())}
        return (
            [row["paychecks"], row["hours"], row["wages"], *mid]
            + [row[key] for key, _label, _c in MONEY]
            + [taxed.get(t["key"], Decimal("0.00")) for t in data["non_cash"]]
        )

    for row in data[view]:
        w.writerow([_csv_safe(str(row[key])) for _l, key in lead] + cells(row))
    w.writerow(["Total"] + [""] * (len(lead) - 1) + cells(data["total"]))
    return out.getvalue()
