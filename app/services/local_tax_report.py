"""The local tax report (#1691): what was withheld for the company's local
tax jurisdictions in a quarter (or any range of pay dates), grouped by the
collector it is paid to.

For the earned income tax it lists what Pennsylvania's quarterly return asks
for (Act 511 Section 512(a)(4): each employee's name, address, Social
Security number, compensation and tax, the political subdivisions, the
totals): a row per employee, resident code, work code and rate, and the
totals by resident code. Then the Local Services Tax by jurisdiction, a row
per employee.

It reads only the rows the pay runs froze on their stubs
(pay_stub_local_taxes) of processed runs, by pay date; never a jurisdiction's
rates. A jurisdiction's collector is the one it has now.

Make Bill bills a collector for the rows no standing bill holds yet and marks
each one, so nothing is billed twice; voiding the bill frees them.
"""

from __future__ import annotations

import io
from datetime import date
from decimal import Decimal
from typing import Callable, Optional

from sqlalchemy.orm import Session, joinedload

from app.models.contacts import Vendor
from app.models.local_tax import EIT, LST, LocalTaxJurisdiction, PayStubLocalTax
from app.models.payroll import Employee, PayRun, PayRunStatus, PayStub
from app.services import benefits_engine
from app.services.accounting import _q
from app.services.employee_ssn import masked
from app.services.local_tax import KIND_WORDS, LocalTaxProblem, _d, default_account
from app.services.tax_forms.tax_liability import _quarter_bounds

ZERO = Decimal("0")
NO_COLLECTOR = "No collector set"
NO_COLLECTOR_HOW = (
    "Choose the tax collector on the jurisdiction (Local Taxes → "
    "Jurisdictions), then make the bill."
)


class Period:
    """The pay dates a report covers: a calendar quarter, or two dates."""

    def __init__(self, year=None, quarter=None, start=None, end=None):
        if start or end:
            if not (start and end) or year or quarter:
                raise LocalTaxProblem(
                    "Give a year and quarter, or a start and an end date."
                )
            if end < start:
                raise LocalTaxProblem("The end date is before the start date.")
            self.start, self.end = start, end
            self.words = f"Pay dates {start:%m/%d/%Y} to {end:%m/%d/%Y}"
            self.tag = f"{start:%Y%m%d}-{end:%Y%m%d}"
        else:
            if not (year and quarter):
                raise LocalTaxProblem(
                    "Give a year and quarter, or a start and an end date."
                )
            self.start, self.end = _quarter_bounds(year, quarter)
            self.words = f"Quarter {quarter}, {year}"
            self.tag = f"{year}Q{quarter}"


def _collector_id(row: PayStubLocalTax) -> Optional[int]:
    j = row.jurisdiction
    if row.kind == LST and j.lst_collector_vendor_id:
        return j.lst_collector_vendor_id
    return j.collector_vendor_id


def _address(who) -> list[str]:
    """A vendor's or an employee's address, line by line."""
    if who is None:
        return []
    city = ", ".join(
        x for x in (who.city, " ".join(y for y in (who.state, who.zip) if y)) if x
    )
    return [x for x in (who.address1, who.address2, city) if x]


def _rows(db: Session, period: Period) -> list[PayStubLocalTax]:
    return (
        db.query(PayStubLocalTax)
        .join(PayStub, PayStubLocalTax.pay_stub_id == PayStub.id)
        .join(PayRun, PayStub.pay_run_id == PayRun.id)
        .options(
            joinedload(PayStubLocalTax.pay_stub).joinedload(PayStub.employee),
            joinedload(PayStubLocalTax.pay_stub).joinedload(PayStub.pay_run),
            joinedload(PayStubLocalTax.jurisdiction).selectinload(
                LocalTaxJurisdiction.collector
            ),
            joinedload(PayStubLocalTax.jurisdiction).selectinload(
                LocalTaxJurisdiction.lst_collector
            ),
        )
        .filter(
            PayRun.status == PayRunStatus.PROCESSED,
            PayRun.pay_date >= period.start,
            PayRun.pay_date <= period.end,
        )
        .order_by(PayStubLocalTax.id)
        .all()
    )


def _by_name(emp: Employee) -> tuple:
    return ((emp.last_name or "").lower(), (emp.first_name or "").lower(), emp.id)


def _eit_part(rows: list) -> dict:
    lines: dict = {}
    for r in rows:
        emp = r.pay_stub.employee
        # a stub's own frozen codes and rate: a move or a new rate during
        # the quarter is a row of its own
        key = (emp.id, r.resident_code, r.resident_name, r.work_code, r.work_name)
        key += (_d(r.rate), r.rate_basis)
        line = lines.setdefault(
            key,
            {
                "employee": emp,
                "resident_code": r.resident_code or "",
                "resident_name": r.resident_name or "Not set",
                "work_code": r.work_code or "",
                "work_name": r.work_name or "Not set",
                "rate": _d(r.rate),
                "rate_basis": r.rate_basis or "",
                "wages": ZERO,
                "tax": ZERO,
            },
        )
        line["wages"] += _d(r.wages)
        line["tax"] += _d(r.amount)
    out = sorted(
        lines.values(),
        key=lambda x: (
            _by_name(x["employee"]),
            x["resident_code"],
            x["work_code"],
            x["rate"],
        ),
    )
    residents: dict = {}
    for line in out:
        got = residents.setdefault(
            (line["resident_code"], line["resident_name"]),
            {
                "resident_code": line["resident_code"],
                "resident_name": line["resident_name"],
                "people": set(),
                "wages": ZERO,
                "tax": ZERO,
            },
        )
        got["people"].add(line["employee"].id)
        got["wages"] += line["wages"]
        got["tax"] += line["tax"]
    return {
        "rows": out,
        "residents": [
            {**v, "people": len(v["people"])} for _k, v in sorted(residents.items())
        ],
        "people": len({x["employee"].id for x in out}),
        "wages": _q(sum((x["wages"] for x in out), ZERO)),
        "tax": _q(sum((x["tax"] for x in out), ZERO)),
    }


def _lst_part(rows: list) -> list[dict]:
    places: dict = {}
    for r in rows:
        place = places.setdefault(
            r.jurisdiction_id,
            {"name": r.jurisdiction_name, "code": r.work_code or "", "lines": {}},
        )
        emp = r.pay_stub.employee
        line = place["lines"].setdefault(
            emp.id,
            {"employee": emp, "pays": 0, "wages": ZERO, "tax": ZERO, "exempt": 0},
        )
        line["wages"] += _d(r.wages)
        line["tax"] += _d(r.amount)
        line["pays" if r.amount else "exempt"] += 1
    out = []
    for place in sorted(places.values(), key=lambda p: p["name"].lower()):
        lines = sorted(place["lines"].values(), key=lambda x: _by_name(x["employee"]))
        out.append(
            {
                "name": place["name"],
                "code": place["code"],
                "rows": lines,
                "people": sum(1 for x in lines if x["tax"]),
                "tax": _q(sum((x["tax"] for x in lines), ZERO)),
            }
        )
    return out


def _billing(db: Session, rows: list) -> dict:
    live = benefits_engine.live_bills(db, {r.bill_id for r in rows})
    billed, todo, on = ZERO, [], {}
    for r in rows:
        amount = _d(r.amount)
        if not amount:
            continue
        if r.bill_id in live:
            billed += amount
            on[r.bill_id] = on.get(r.bill_id, ZERO) + amount
        else:
            todo.append(r)
    return {
        "billed": _q(billed),
        "unbilled": _q(sum((_d(r.amount) for r in todo), ZERO)),
        "rows": todo,
        "bills": [
            {
                "bill_id": i,
                "bill_number": live[i].bill_number or str(i),
                "amount": _q(amount),
            }
            for i, amount in sorted(on.items())
        ],
    }


def build(db: Session, period: Period, collector_id: Optional[int] = None) -> dict:
    """The report for a period. `collector_id` keeps one collector (0: the
    jurisdictions with none set); None is every collector."""
    groups: dict = {}
    for r in _rows(db, period):
        # nothing to report: the jurisdiction has no earned income tax
        if r.kind == EIT and not (r.rate or r.amount):
            continue
        groups.setdefault(_collector_id(r), []).append(r)
    if collector_id is not None:
        groups = {k: v for k, v in groups.items() if (k or 0) == collector_id}
    collectors = []
    for vendor_id, rows in groups.items():
        vendor = db.get(Vendor, vendor_id) if vendor_id else None
        eit = _eit_part([r for r in rows if r.kind == EIT])
        lst = _lst_part([r for r in rows if r.kind == LST])
        lst_tax = _q(sum((p["tax"] for p in lst), ZERO))
        collectors.append(
            {
                "vendor_id": vendor_id,
                "name": vendor.name if vendor else NO_COLLECTOR,
                "address": _address(vendor),
                "how": "" if vendor else NO_COLLECTOR_HOW,
                "eit": eit,
                "lst": lst,
                "lst_tax": lst_tax,
                "total": _q(eit["tax"] + lst_tax),
                "billing": _billing(db, rows),
            }
        )
    collectors.sort(key=lambda c: (c["vendor_id"] is None, c["name"].lower()))
    return {
        "period": period,
        "prepared": date.today(),
        "collectors": collectors,
        "total": _q(sum((c["total"] for c in collectors), ZERO)),
    }


def make_bill(
    db: Session, period: Period, vendor_id: int, bill_date: Optional[date] = None
):
    """A bill to the collector for what of the period no standing bill holds
    yet: a line per tax and jurisdiction, debiting the liability account the
    pay run credited. benefits_engine.AlreadyBilled when every amount is on
    a standing bill; LocalTaxProblem when there is nothing to bill."""
    from app.routes.bills import create_bill
    from app.schemas.bills import BillCreate, BillLineCreate

    vendor = db.get(Vendor, vendor_id)
    if vendor is None:
        raise LocalTaxProblem("The tax collector chosen is not on file.")
    report = build(db, period, vendor_id)
    if not report["total"]:
        raise LocalTaxProblem(
            f"Nothing to bill: no local tax was withheld for {vendor.name} in "
            f"{period.words}."
        )
    billing = report["collectors"][0]["billing"]
    if not billing["rows"]:
        names = ", ".join(f"{b['bill_number']}" for b in billing["bills"])
        raise benefits_engine.AlreadyBilled(
            f"Already billed: every amount here is on {names}. Void that bill to "
            "bill the amounts again.",
            billing["bills"],
        )
    groups: dict = {}
    for r in billing["rows"]:
        acct = r.liability_account_id or default_account(db, create=True).id
        key = (r.kind, r.jurisdiction_id, acct)
        groups.setdefault(key, [r, ZERO])[1] += _d(r.amount)
    lines = []
    for (kind, _jid, acct), (row, amount) in sorted(groups.items()):
        code = row.jurisdiction.code
        lines.append(
            BillLineCreate(
                account_id=acct,
                description=(
                    f"{KIND_WORDS[kind]}, {row.jurisdiction.name}"
                    f"{f' ({code})' if code else ''}, {period.words}"
                ),
                quantity=1,
                rate=float(_q(amount)),
            )
        )
    ids = [r.id for r in billing["rows"]]
    bill = create_bill(
        BillCreate(
            vendor_id=vendor_id,
            bill_number=benefits_engine._free_bill_number(
                db, vendor_id, f"LOCALTAX-{period.tag}"
            ),
            date=bill_date or period.end,
            terms="Net 30",
            notes=f"Local taxes withheld: {vendor.name}, {period.words}",
            lines=lines,
        ),
        db,
    )
    db.query(PayStubLocalTax).filter(PayStubLocalTax.id.in_(ids)).update(
        {PayStubLocalTax.bill_id: bill.id}, synchronize_session=False
    )
    db.commit()
    return bill


# ---------------------------------------------------------------------------
# What each output shows
# ---------------------------------------------------------------------------


def _ssn_words(ssn_for: Optional[Callable]) -> Callable[[Employee], str]:
    """An employee's number as an output shows it: the last four, or the
    full one where ``ssn_for`` (the route's audited door) answers one, read
    once per employee."""
    seen: dict = {}

    def words(emp: Employee) -> str:
        if emp.id not in seen:
            full = ssn_for(emp) if ssn_for is not None else None
            seen[emp.id] = full or masked(emp.ssn_last_four)
        return seen[emp.id]

    return words


def as_json(report: dict) -> dict:
    """For the screen: Social Security numbers are the last four, always."""
    ssn = _ssn_words(None)

    def person(emp: Employee) -> dict:
        return {
            "employee_id": emp.id,
            "name": emp.full_name,
            "ssn_masked": ssn(emp),
            "address": _address(emp),
        }

    def eit_row(x: dict) -> dict:
        kept = ("resident_code", "resident_name", "work_code", "work_name")
        return {
            **person(x["employee"]),
            **{k: x[k] for k in kept},
            "rate": float(x["rate"]),
            "rate_basis": x["rate_basis"],
            "wages": float(_q(x["wages"])),
            "tax": float(_q(x["tax"])),
        }

    period = report["period"]
    return {
        "start": period.start.isoformat(),
        "end": period.end.isoformat(),
        "period_words": period.words,
        "prepared": report["prepared"].isoformat(),
        "total": float(report["total"]),
        "collectors": [
            {
                "vendor_id": c["vendor_id"],
                "name": c["name"],
                "address": c["address"],
                "how": c["how"],
                "eit": {
                    "rows": [eit_row(x) for x in c["eit"]["rows"]],
                    "residents": [
                        {
                            **x,
                            "wages": float(_q(x["wages"])),
                            "tax": float(_q(x["tax"])),
                        }
                        for x in c["eit"]["residents"]
                    ],
                    "people": c["eit"]["people"],
                    "wages": float(c["eit"]["wages"]),
                    "tax": float(c["eit"]["tax"]),
                },
                "lst": [
                    {
                        "name": p["name"],
                        "code": p["code"],
                        "people": p["people"],
                        "tax": float(p["tax"]),
                        "rows": [
                            {
                                **person(x["employee"]),
                                "pays": x["pays"],
                                "exempt_pays": x["exempt"],
                                "wages": float(_q(x["wages"])),
                                "tax": float(_q(x["tax"])),
                            }
                            for x in p["rows"]
                        ],
                    }
                    for p in c["lst"]
                ],
                "lst_tax": float(c["lst_tax"]),
                "total": float(c["total"]),
                "billing": {
                    "billed": float(c["billing"]["billed"]),
                    "unbilled": float(c["billing"]["unbilled"]),
                    "bills": [
                        {**b, "amount": float(b["amount"])}
                        for b in c["billing"]["bills"]
                    ],
                },
            }
            for c in report["collectors"]
        ],
    }


CSV_COLUMNS = (
    "collector",
    "tax",
    "last_name",
    "first_name",
    "ssn",
    "address1",
    "address2",
    "city",
    "state",
    "zip",
    "resident_code",
    "resident_name",
    "work_code",
    "work_name",
    "wages",
    "rate_percent",
    "rate_basis",
    "tax_withheld",
)


def csv_text(report: dict, ssn_for: Optional[Callable] = None) -> str:
    """A row per employee line, `tax` EIT or LST, plain numbers."""
    from app.services.csv_export import _SafeWriter

    ssn = _ssn_words(ssn_for)
    buf = io.StringIO()
    w = _SafeWriter(buf)
    w.writerow(CSV_COLUMNS)

    def person(emp: Employee) -> list:
        return [emp.last_name, emp.first_name, ssn(emp), emp.address1 or ""] + [
            x or "" for x in (emp.address2, emp.city, emp.state, emp.zip)
        ]

    for c in report["collectors"]:
        for x in c["eit"]["rows"]:
            w.writerow(
                [c["name"], "EIT", *person(x["employee"])]
                + [x["resident_code"], x["resident_name"]]
                + [x["work_code"], x["work_name"], f"{_q(x['wages']):.2f}"]
                + [f"{x['rate']:.4f}", x["rate_basis"], f"{_q(x['tax']):.2f}"]
            )
        for p in c["lst"]:
            for x in p["rows"]:
                w.writerow(
                    [c["name"], "LST", *person(x["employee"]), "", ""]
                    + [p["code"], p["name"], f"{_q(x['wages']):.2f}"]
                    + ["", "", f"{_q(x['tax']):.2f}"]
                )
    return buf.getvalue()


def file_stem(report: dict) -> list:
    who = [c["name"] for c in report["collectors"]]
    return ["Local-Tax", *(who if len(who) == 1 else []), report["period"].tag]


def rate_words(rate: Decimal) -> str:
    """1.2500 as "1.25%", 1.0000 as "1.00%"."""
    text = f"{rate:.4f}"
    while text.endswith("0") and len(text.split(".")[1]) > 2:
        text = text[:-1]
    return text + "%"


def render_html(
    db: Session,
    report: dict,
    ssn_for: Optional[Callable] = None,
    full_asked: bool = False,
) -> str:
    """The printed report (local_tax_report.html), each collector on its own
    page; the footer once, in the flow at the end."""
    from app.services.payroll_documents import employer_block
    from app.services.pdf_service import _render
    from app.services.settings_service import get_all_settings

    missing = {
        x["employee"].id
        for c in report["collectors"]
        for part in (c["eit"], *c["lst"])
        for x in part["rows"]
        if not x["employee"].has_full_ssn
    }
    return _render(
        "local_tax_report.html",
        get_all_settings(db),
        report=report,
        employer=employer_block(db),
        ssn=_ssn_words(ssn_for),
        address=_address,
        rate_words=rate_words,
        missing_full_ssn=len(missing) if full_asked else 0,
    )
