"""Union payroll, piece 3 (#1654): the monthly fund report a union contractor
sends to each fund office, in one general layout.

One report covers ONE local and ONE fund office (the funds' vendor) for ONE
month. Funds with no fund office are reported together under "No fund office
set". It reads only what the pay runs froze on their stubs (the
pay_stub_union_funds and pay_stub_union_wages lines), never the sheets.

Which pay is in a month: the processed pay runs whose period END date falls
in it (the "week ending" basis, the default) or, by choice, whose pay date
does. A void or draft run never is.

A row per member and classification: hours worked (the hours the funds were
charged for at that classification), hours reported (as each fund counts
them: overtime weighted for a fund on hours paid or charged at the overtime
multiplier), the wages for those hours, an amount per fund and the row's
total. Funds that count hours the same way share one Hours reported column;
when they differ the report has a column per way, lettered (Hours
reported A, B), with a key naming each letter's funds.

Social Security numbers are the last four unless the caller passes
``ssn_for``, the route's door to employee_ssn.full_ssn_for_document (an
administrator signed in, audited per employee per document). Nothing here
logs or formats a full number into a message.

The bill: Make Bill bills, through benefits_engine.bill_lines, the stub
benefit lines (pay_stub_benefits) of the funds' codes on the report's stubs
that no standing bill holds yet, and marks them, so the Benefits remittance
screen and this report agree on what is billed.
"""

from __future__ import annotations

import calendar
import io
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.models.benefits import PayStubBenefit
from app.models.contacts import Vendor
from app.models.payroll import Employee, PayRun, PayRunStatus, PayStub
from app.models.union_payroll import (
    PayStubUnionFund,
    PayStubUnionWage,
    UnionFundOfficeAccount,
    UnionLocal,
)
from app.services import benefits_engine
from app.services.accounting import _q

ZERO = Decimal("0")
BASES = ("period_end", "pay_date")
BASIS_WORDS = {
    "period_end": "pay periods ending in the month",
    "pay_date": "pay dates in the month",
}
PAID_BY_WORDS = {
    "employer": "Employer",
    "member": "Member",
    "taxed_then_deducted": "Taxed, then deducted",
}
NO_OFFICE = "No fund office set"
NO_OFFICE_HOW = (
    "These funds have no fund office. Choose one for each fund on the Union "
    "Payroll page (the local's Funds, Edit, Fund office) to report and bill "
    "it with that office's other funds."
)


class ReportProblem(ValueError):
    """A sentence saying why the report can't be made as asked."""


def _d(v) -> Decimal:
    if v is None:
        return ZERO
    return v if isinstance(v, Decimal) else Decimal(str(v))


def month_range(month: str) -> tuple[date, date]:
    """'2026-07' -> (2026-07-01, 2026-07-31); ReportProblem otherwise."""
    try:
        y, m = (int(x) for x in str(month).split("-"))
        first = date(y, m, 1)
    except (TypeError, ValueError):
        raise ReportProblem("Choose the month as YYYY-MM, like 2026-07.") from None
    return first, date(y, m, calendar.monthrange(y, m)[1])


def month_words(month: str) -> str:
    first, _ = month_range(month)
    return f"{calendar.month_name[first.month]} {first.year}"


def masked(last_four: Optional[str]) -> str:
    """The last four as a printed report shows them: XXX-XX-1234."""
    return f"XXX-XX-{last_four}" if last_four else ""


def rate_words(basis: str, rate, flat) -> str:
    """A fund's rate in words: $10.00/hr, 5%, $25.00 a month, + $0.25/hr."""
    rate = _d(rate)
    if basis in ("percent_gross", "percent_straight_rate"):
        out = f"{rate.normalize():f}%"
    elif basis == "flat_monthly":
        out = f"${_q(rate):,.2f} a month"
    else:
        two = _q(rate)
        out = f"${two:,.2f}/hr" if rate == two else f"${rate.normalize():,f}/hr"
    if flat:
        out += f" + ${_d(flat):,.2f}/hr"
    return out


# ---------------------------------------------------------------------------
# Fund offices
# ---------------------------------------------------------------------------


def _vendor_address(v: Optional[Vendor]) -> list[str]:
    if v is None:
        return []
    city = ", ".join(
        x for x in (v.city, " ".join(y for y in (v.state, v.zip) if y)) if x
    )
    return [x for x in (v.address1, v.address2, city) if x]


def account_number(db: Session, local_id: int, vendor_id: Optional[int]) -> str:
    """The company's account number with the fund office for this local:
    the one set on the fund report, else the vendor's own Account number."""
    if vendor_id is None:
        return ""
    row = (
        db.query(UnionFundOfficeAccount)
        .filter_by(local_id=local_id, vendor_id=vendor_id)
        .first()
    )
    if row is not None and (row.account_number or "").strip():
        return row.account_number.strip()
    v = db.get(Vendor, vendor_id)
    return (v.account_number or "").strip() if v is not None else ""


def set_account_number(
    db: Session, local_id: int, vendor_id: int, number: Optional[str]
) -> str:
    row = (
        db.query(UnionFundOfficeAccount)
        .filter_by(local_id=local_id, vendor_id=vendor_id)
        .first()
    )
    text = (number or "").strip() or None
    if row is None:
        row = UnionFundOfficeAccount(local_id=local_id, vendor_id=vendor_id)
        db.add(row)
    row.account_number = text
    db.flush()
    return account_number(db, local_id, vendor_id)


def offices(db: Session, local: UnionLocal) -> list[dict]:
    """The fund offices of a local's funds, each with its funds, and the
    funds with no office as one entry (vendor_id null)."""
    by: dict = {}
    for f in local.funds:
        by.setdefault(f.vendor_id, []).append(f)
    out = []
    for vid, funds in by.items():
        v = db.get(Vendor, vid) if vid else None
        out.append(
            {
                "vendor_id": vid,
                "vendor_name": v.name if v else NO_OFFICE,
                "account_number": account_number(db, local.id, vid),
                "funds": [
                    {"id": f.id, "name": f.name, "is_active": bool(f.is_active)}
                    for f in funds
                ],
            }
        )
    out.sort(key=lambda o: (o["vendor_id"] is None, o["vendor_name"].lower()))
    return out


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------


@dataclass
class _Row:
    employee: Employee
    classification_id: Optional[int]
    classification_name: str
    hours_worked: Decimal = ZERO
    wages: Decimal = ZERO
    # fund id -> hours reported (None: no line of that fund)
    reported: dict = field(default_factory=dict)
    amounts: dict = field(default_factory=dict)
    shortfalls: list = field(default_factory=list)


def _runs(db: Session, first: date, last: date, basis: str) -> list[PayRun]:
    col = PayRun.period_end if basis == "period_end" else PayRun.pay_date
    return (
        db.query(PayRun)
        .filter(
            PayRun.status == PayRunStatus.PROCESSED,
            col >= first,
            col <= last,
        )
        .order_by(PayRun.pay_date, PayRun.id)
        .all()
    )


def build(
    db: Session,
    local_id: int,
    vendor_id: Optional[int],
    month: str,
    basis: str = "period_end",
) -> dict:
    """The report as data (Social Security numbers are not in it: see
    ``member_rows``)."""
    if basis not in BASES:
        raise ReportProblem(
            "Choose which pay goes in the month: period_end (pay periods "
            "ending in it) or pay_date (pay dates in it)."
        )
    first, last = month_range(month)
    local = db.get(UnionLocal, local_id)
    if local is None:
        raise ReportProblem("That local is not on file.")
    vendor = None
    if vendor_id is not None:
        vendor = db.get(Vendor, vendor_id)
        if vendor is None:
            raise ReportProblem("That fund office is not on file as a vendor.")
    office_funds = [f for f in local.funds if f.vendor_id == vendor_id]
    if not office_funds:
        raise ReportProblem(
            f"{local.name} has no fund paid to "
            f"{vendor.name if vendor else 'no fund office'}."
        )
    fund_ids = {f.id for f in office_funds}
    runs = _runs(db, first, last, basis)
    run_ids = [r.id for r in runs]
    lines = []
    if run_ids:
        lines = (
            db.query(PayStubUnionFund)
            .join(PayStub, PayStubUnionFund.pay_stub_id == PayStub.id)
            .filter(
                PayStub.pay_run_id.in_(run_ids),
                PayStubUnionFund.local_id == local.id,
                PayStubUnionFund.fund_id.in_(fund_ids),
            )
            .order_by(PayStubUnionFund.pay_stub_id, PayStubUnionFund.sort_order)
            .all()
        )
    stub_ids = sorted({ln.pay_stub_id for ln in lines})
    stubs = {s.id: s for s in db.query(PayStub).filter(PayStub.id.in_(stub_ids))}
    used_runs = {stubs[s].pay_run_id for s in stub_ids}
    run_by_id = {r.id: r for r in runs}

    # every fund line of the local on those stubs: the hours a group of work
    # was charged for, whichever office's fund charged it
    all_lines = (
        db.query(PayStubUnionFund)
        .filter(
            PayStubUnionFund.pay_stub_id.in_(stub_ids),
            PayStubUnionFund.local_id == local.id,
        )
        .all()
        if stub_ids
        else []
    )
    wage_lines = (
        db.query(PayStubUnionWage)
        .filter(PayStubUnionWage.pay_stub_id.in_(stub_ids))
        .all()
        if stub_ids
        else []
    )

    rows: dict = {}

    def row(stub, cid, cname) -> _Row:
        key = (stub.employee_id, cid if cid is not None else cname)
        r = rows.get(key)
        if r is None:
            r = rows[key] = _Row(stub.employee, cid, cname)
        return r

    # hours worked by (stub, classification): per sheet the group's hours
    # (each fund line of the group carries them), summed over the sheets; a
    # stub with only monthly lines takes the monthly line's hours
    names = {}
    for stub_id in stub_ids:
        stub = stubs[stub_id]
        groups: dict = {}
        monthly: dict = {}
        for ln in (x for x in all_lines if x.pay_stub_id == stub_id):
            names[ln.classification_id] = ln.classification_name
            if ln.basis == "flat_monthly":
                monthly[ln.classification_id] = max(
                    monthly.get(ln.classification_id, ZERO), _d(ln.hours_worked)
                )
                continue
            key = (ln.sheet_id, ln.classification_id)
            groups[key] = max(groups.get(key, ZERO), _d(ln.hours_worked))
        if groups:
            for (_sheet, cid), hours in groups.items():
                row(stub, cid, names[cid]).hours_worked += hours
        else:
            for cid, hours in monthly.items():
                row(stub, cid, names[cid]).hours_worked += hours
        # the wages, on the classification the funds were charged at
        home_cls = stub.employee.union_classification_id if stub.employee else None
        for w in (x for x in wage_lines if x.pay_stub_id == stub_id):
            if w.line_kind == "allowance":
                # a daily allowance is no wage for hours (the sheet's options)
                continue
            cid = w.fund_classification_id
            if cid is None:
                cid = w.classification_id if w.local_id == local.id else home_cls
            if cid is None or cid not in names:
                # hours no fund of the local was charged for
                continue
            row(stub, cid, names[cid]).wages += _d(w.amount)

    shortfalls = []
    funds_seen: dict = {}
    for ln in lines:
        stub = stubs[ln.pay_stub_id]
        r = row(stub, ln.classification_id, ln.classification_name)
        amount = _d(ln.employee_amount) + _d(ln.employer_amount)
        r.amounts[ln.fund_id] = r.amounts.get(ln.fund_id, ZERO) + amount
        if ln.basis != "flat_monthly":
            r.reported[ln.fund_id] = r.reported.get(ln.fund_id, ZERO) + _d(
                ln.hours_reported
            )
        seen = funds_seen.setdefault(ln.fund_id, {"rates": set(), "basis": ln.basis})
        seen["rates"].add((_d(ln.rate), _d(ln.flat_amount) or None, ln.basis))
        if ln.employee_amount_figured is not None:
            run = run_by_id[stub.pay_run_id]
            gap = _q(_d(ln.employee_amount_figured) - _d(ln.employee_amount))
            item = {
                "employee_id": stub.employee_id,
                "employee_name": _name(stub.employee),
                "fund_id": ln.fund_id,
                "fund_name": ln.fund_name,
                "classification_name": ln.classification_name,
                "withheld": float(_q(_d(ln.employee_amount))),
                "figured": float(_q(_d(ln.employee_amount_figured))),
                "short": float(gap),
                "pay_run_id": run.id,
                "period_start": run.period_start,
                "period_end": run.period_end,
                "pay_date": run.pay_date,
            }
            r.shortfalls.append(item)
            shortfalls.append(item)

    # the fund columns: the office's active funds and any fund with an amount
    funds = [
        f
        for f in sorted(office_funds, key=lambda f: (f.sort_order, f.id))
        if f.is_active or f.id in funds_seen
    ]
    columns = []
    for f in funds:
        rates = funds_seen.get(f.id, {}).get("rates") or set()
        if len(rates) == 1:
            rate, flat, basis_ = next(iter(rates))
            words = rate_words(basis_, rate, flat)
        elif rates:
            words = "varies"
        else:
            words = ""
        columns.append(
            {
                "fund_id": f.id,
                "name": f.name,
                "paid_by": f.paid_by,
                "paid_by_words": PAID_BY_WORDS.get(f.paid_by, f.paid_by),
                "basis": f.basis,
                "rate_words": words,
                "total": ZERO,
            }
        )

    # a member's classification no fund of this office charged is not on
    # this office's report; a member's rows in the sheet's order
    place = {c.id: (c.sort_order, c.id) for c in local.classifications}
    ordered = sorted(
        (r for r in rows.values() if r.amounts or r.reported),
        key=lambda r: (
            (r.employee.last_name or "").lower(),
            (r.employee.first_name or "").lower(),
            r.employee.id,
            place.get(r.classification_id, (10**6, 0)),
            r.classification_name.lower(),
        ),
    )
    hours_groups = _hours_groups(columns, ordered)
    for c in columns:
        c["total"] = _q(sum((r.amounts.get(c["fund_id"], ZERO) for r in ordered), ZERO))

    report_lines = [ln.id for ln in lines]
    due = _q(sum((c["total"] for c in columns), ZERO))
    billing = _billing(db, lines, due)
    members = {r.employee.id for r in ordered}
    return {
        "local": local,
        "vendor": vendor,
        "local_id": local.id,
        "local_name": local.name,
        "vendor_id": vendor_id,
        "vendor_name": vendor.name if vendor else NO_OFFICE,
        "vendor_address": _vendor_address(vendor),
        "no_office_note": NO_OFFICE_HOW if vendor is None else "",
        "account_number": account_number(db, local.id, vendor_id),
        "month": f"{first.year:04d}-{first.month:02d}",
        "month_words": month_words(month),
        "first": first,
        "last": last,
        "basis": basis,
        "basis_words": BASIS_WORDS[basis],
        "prepared": date.today(),
        "runs": [
            {
                "id": r.id,
                "period_start": r.period_start,
                "period_end": r.period_end,
                "pay_date": r.pay_date,
            }
            for r in runs
            if r.id in used_runs
        ],
        "columns": columns,
        "hours_groups": hours_groups,
        "rows": ordered,
        "shortfalls": shortfalls,
        "members": len(members),
        "missing_full_ssn": sum(
            1
            for e in {r.employee.id: r.employee for r in ordered}.values()
            if not e.ssn_enc
        ),
        "total_hours_worked": _q(sum((r.hours_worked for r in ordered), ZERO)),
        "total_wages": _q(sum((r.wages for r in ordered), ZERO)),
        "total_due": due,
        "line_ids": report_lines,
        "billing": billing,
    }


def _name(emp: Optional[Employee]) -> str:
    if emp is None:
        return ""
    return ", ".join(x for x in (emp.last_name, emp.first_name) if x)


def _hours_groups(columns: list, rows: list) -> list[dict]:
    """The Hours reported columns: funds whose hours agree on every row
    they both charged share one (a fund on hours paid, which weights
    overtime, has one of its own when a row has overtime). A flat monthly
    fund counts no hours. Each: {"fund_ids", "title", "funds" (names)}."""
    groups: list = []
    for c in columns:
        if c["basis"] == "flat_monthly":
            continue
        fid = c["fund_id"]
        if not any(fid in r.reported for r in rows):
            continue
        for g in groups:
            if all(
                _q(r.reported[fid]) == _q(r.reported[o])
                for r in rows
                for o in g["fund_ids"]
                if fid in r.reported and o in r.reported
            ):
                g["fund_ids"].append(fid)
                g["funds"].append(c["name"])
                break
        else:
            groups.append({"fund_ids": [fid], "funds": [c["name"]]})
    # One way of counting: "Hours reported". More: a letter each (Hours
    # reported A, B), with a key under the table naming each letter's funds.
    # A heading never carries fund names: a clerk finds the fund in the key
    # once and then reads one short-headed column, however many funds the
    # local has and however long their names are.
    # The key names the funds of the smaller ways and calls the largest
    # "all other funds" (when it is larger than every other and has more
    # than one fund), so the clerk reads the exceptions, not a list of
    # nearly every fund.
    by_id = {c["fund_id"]: c for c in columns}
    sizes = sorted((len(g["fund_ids"]) for g in groups), reverse=True)
    largest = None
    if len(sizes) > 1 and sizes[0] > max(1, sizes[1]):
        largest = next(
            i for i, g in enumerate(groups) if len(g["fund_ids"]) == sizes[0]
        )
    for i, g in enumerate(groups):
        if len(groups) == 1:
            g["letter"], g["title"], g["key"] = "", "Hours reported", ""
            continue
        letter = _letter(i)
        overtime = any(by_id[f]["basis"] == "hours_paid" for f in g["fund_ids"])
        names = "all other funds" if i == largest else ", ".join(g["funds"])
        g["letter"] = letter
        g["title"] = f"Hours reported {letter}"
        g["key"] = f"Hours reported {letter}: {names}" + (
            " (overtime hours counted at the overtime multiplier)" if overtime else ""
        )
    return groups


def _letter(i: int) -> str:
    """A, B, ... Z, AA, AB, ..."""
    out = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return out


# ---------------------------------------------------------------------------
# The printed layout: how many fund columns fit a page, in bands
# ---------------------------------------------------------------------------

# Every column's printed width in hundredths of an inch, at the template's
# sizes (body figures 8pt, headings 7pt bold, 3px padding a side). Each is
# the room its longest ordinary content needs on one line:
#  - fund: $123,456.78 bold (44.5pt) and "$10.25/hr" at 7.5pt, and a fund
#    name's longer words ("Apprenticeship" in 7pt bold, 51pt) whole;
#  - ssn: XXX-XX-1234 (50pt); hours: 1234.50 and "reported A";
#  - wages: $1,234,567.89; total: $1,234,567.89 bold;
#  - name: a long surname with its comma ("Vandersomething,") whole.
# The template reads these numbers, so the test of the banding and the page
# use the same ones.
PRINT_WIDTHS = {
    "name": 110,
    "ssn": 78,
    "member": 55,
    "class": 90,
    "hours": 60,
    "wages": 80,
    "fund": 80,
    "total": 85,
}
# The room inside the margins (0.4in a side), the smaller of Letter and A4,
# so the same banding holds on either paper.
PAGE_ROOM = {"portrait": 745, "landscape": 1020}


def _cap(room: int, fixed: int, total: bool) -> int:
    left = room - fixed - (PRINT_WIDTHS["total"] if total else 0)
    return max(0, left // PRINT_WIDTHS["fund"])


def first_band_fixed(n_hours: int) -> int:
    """The width of the first band's own columns: member, SSN, member
    number, classification, hours worked, each Hours reported column and
    the gross wages."""
    w = PRINT_WIDTHS
    return (
        w["name"]
        + w["ssn"]
        + w["member"]
        + w["class"]
        + w["hours"] * (1 + max(1, n_hours))
        + w["wages"]
    )


def later_band_fixed() -> int:
    """A later band repeats the member and the classification only."""
    return PRINT_WIDTHS["name"] + PRINT_WIDTHS["class"]


def print_bands(n_funds: int, n_hours: int) -> dict:
    """How the printed report lays out its fund columns, decided from the
    counts alone (never from what is typed, so no text moves a column):

    - one table, portrait, when every fund column and the Total fit;
    - else one table, landscape, when they fit there;
    - else landscape in bands: the first carries the member columns, the
      hours, the wages and the first funds; each later band repeats the
      member and classification columns with the next funds; the last
      ends with each row's Total. The fewest bands that hold every fund,
      the funds spread as evenly as the bands' room allows.

    Returns {"landscape", "bands": [{"start", "end", "first", "last"}]}
    (fund columns start..end-1, in report order)."""
    fixed1, fixed2 = first_band_fixed(n_hours), later_band_fixed()
    if n_funds <= _cap(PAGE_ROOM["portrait"], fixed1, True):
        return {"landscape": False, "bands": [_band(0, n_funds, True, True)]}
    room = PAGE_ROOM["landscape"]
    if n_funds <= _cap(room, fixed1, True):
        return {"landscape": True, "bands": [_band(0, n_funds, True, True)]}
    n = 2
    while True:
        caps = (
            [_cap(room, fixed1, False)]
            + [_cap(room, fixed2, False)] * (n - 2)
            + [_cap(room, fixed2, True)]
        )
        if sum(caps) >= n_funds:
            break
        n += 1
    bands, start, left = [], 0, n_funds
    for i, cap in enumerate(caps):
        rest = sum(caps[i + 1 :])
        take = min(cap, -(-left // (n - i)))
        take = max(take, left - rest)
        bands.append(_band(start, start + take, i == 0, i == n - 1))
        start, left = start + take, left - take
    return {"landscape": True, "bands": bands}


def _band(start: int, end: int, first: bool, last: bool) -> dict:
    return {"start": start, "end": end, "first": first, "last": last}


def band_widths(band: dict, n_hours: int) -> int:
    """A band's columns added up, in hundredths of an inch."""
    fixed = first_band_fixed(n_hours) if band["first"] else later_band_fixed()
    return (
        fixed
        + PRINT_WIDTHS["fund"] * (band["end"] - band["start"])
        + (PRINT_WIDTHS["total"] if band["last"] else 0)
    )


def group_hours(group: dict, r: _Row) -> Optional[Decimal]:
    """A row's hours in an Hours reported column (None: no fund of the
    column charged it)."""
    for fid in group["fund_ids"]:
        if fid in r.reported:
            return _q(r.reported[fid])
    return None


def _benefit_lines(db: Session, lines: list) -> list[PayStubBenefit]:
    """The stub benefit lines behind the report's fund lines: each fund's
    code on each stub."""
    pairs = {(ln.pay_stub_id, ln.benefit_code_id) for ln in lines if ln.benefit_code_id}
    if not pairs:
        return []
    stub_ids = {p[0] for p in pairs}
    found = (
        db.query(PayStubBenefit)
        .filter(PayStubBenefit.pay_stub_id.in_(stub_ids))
        .order_by(PayStubBenefit.id)
        .all()
    )
    return [b for b in found if (b.pay_stub_id, b.benefit_code_id) in pairs]


def _billing(db: Session, lines: list, due: Decimal) -> dict:
    """What of the report a standing bill holds, what is left, and whether
    the stub benefit lines tie to the report (they do for every run made
    since the fund lines were reconciled to what was withheld)."""
    blines = _benefit_lines(db, lines)
    live = benefits_engine.live_bills(db, {b.remittance_bill_id for b in blines})
    billed = unbilled = ZERO
    bills: dict = {}
    for b in blines:
        amount = _d(b.employee_amount) + _d(b.employer_amount)
        bill = live.get(b.remittance_bill_id)
        if bill is None:
            unbilled += amount
            continue
        billed += amount
        got = bills.setdefault(
            bill.id,
            {"bill_id": bill.id, "bill_number": bill.bill_number, "amount": ZERO},
        )
        got["amount"] += amount
    total = _q(billed + unbilled)
    problem = ""
    if total != due:
        problem = (
            f"The pay stubs' fund amounts on file ({_money(total)}) do not match "
            f"this report's total due ({_money(due)}), so it can't be billed "
            "from here. Bill it from Benefits, Remittance, and check the runs "
            "listed."
        )
    return {
        "billed": _q(billed),
        "unbilled": _q(unbilled),
        "bills": [
            {**x, "amount": _q(x["amount"])}
            for x in sorted(bills.values(), key=lambda x: x["bill_id"])
        ],
        "problem": problem,
        "benefit_line_ids": [b.id for b in blines],
    }


def _money(v) -> str:
    v = _q(_d(v))
    return f"-${-v:,.2f}" if v < 0 else f"${v:,.2f}"


def make_bill(db: Session, report: dict, bill_date: Optional[date] = None):
    """The vendor bill for what of the report no standing bill holds yet,
    through the benefits remittance path (benefits_engine.bill_lines), so
    the liability accounts clear as a benefits remittance clears them and
    each line billed is marked. ReportProblem for no fund office or a
    report that does not tie; benefits_engine.AlreadyBilled when every
    amount is on a standing bill."""
    if report["vendor_id"] is None:
        raise ReportProblem(NO_OFFICE_HOW)
    billing = report["billing"]
    if billing["problem"]:
        raise ReportProblem(billing["problem"])
    if not report["rows"]:
        raise ReportProblem(
            f"Nothing to bill: no processed pay for {report['local_name']}'s "
            f"funds paid to {report['vendor_name']} in {report['month_words']}."
        )
    blines = (
        db.query(PayStubBenefit)
        .filter(PayStubBenefit.id.in_(billing["benefit_line_ids"]))
        .order_by(PayStubBenefit.id)
        .all()
    )
    blines = [b for b in blines if _d(b.employee_amount) or _d(b.employer_amount)]
    local = report["local"]
    tag = (local.local_number or str(local.id)).replace(" ", "")[:12]
    return benefits_engine.bill_lines(
        db,
        report["vendor_id"],
        blines,
        bill_date or report["last"],
        None,
        f"FUNDS-{report['month'].replace('-', '')}-L{tag}",
        (
            f"Union fund report: {report['local_name']}, {report['month_words']}"
            f" ({report['basis_words']})"
        )[:500],
        report["month_words"],
    )


# ---------------------------------------------------------------------------
# What each output prints
# ---------------------------------------------------------------------------


def member_rows(
    report: dict, ssn_for: Optional[Callable[[Employee], Optional[str]]] = None
) -> list[dict]:
    """The rows as printed, in order: each member's classification rows,
    then a member subtotal when the member worked in more than one. A
    member's Social Security number is ``ssn_for(employee)`` when given and
    it answers one, else the last four (XXX-XX-1234), or blank."""
    out = []
    groups = report["hours_groups"]
    columns = report["columns"]
    shown: dict = {}

    def ssn(emp):
        if emp.id not in shown:
            full = ssn_for(emp) if ssn_for is not None else None
            shown[emp.id] = full or masked(emp.ssn_last_four)
        return shown[emp.id]

    rows = report["rows"]
    i = 0
    while i < len(rows):
        emp = rows[i].employee
        mine = []
        while i < len(rows) and rows[i].employee.id == emp.id:
            mine.append(rows[i])
            i += 1
        for r in mine:
            amounts = [_q(r.amounts.get(c["fund_id"], ZERO)) for c in columns]
            out.append(
                {
                    "kind": "line",
                    "employee_id": emp.id,
                    "name": _name(emp),
                    "last_name": emp.last_name or "",
                    "first_name": emp.first_name or "",
                    "ssn": ssn(emp),
                    "member_number": emp.union_member_number or "",
                    "classification": r.classification_name,
                    "hours_worked": _q(r.hours_worked),
                    "hours_reported": [group_hours(g, r) for g in groups],
                    "wages": _q(r.wages),
                    "amounts": amounts,
                    "total": _q(sum(amounts, ZERO)),
                    "short": bool(r.shortfalls),
                }
            )
        if len(mine) > 1:
            amounts = [
                _q(sum((r.amounts.get(c["fund_id"], ZERO) for r in mine), ZERO))
                for c in columns
            ]
            hours = []
            for g in groups:
                vals = [group_hours(g, r) for r in mine]
                vals = [v for v in vals if v is not None]
                hours.append(_q(sum(vals, ZERO)) if vals else None)
            out.append(
                {
                    "kind": "subtotal",
                    "employee_id": emp.id,
                    "name": _name(emp),
                    "classification": "Member total",
                    "hours_worked": _q(sum((r.hours_worked for r in mine), ZERO)),
                    "hours_reported": hours,
                    "wages": _q(sum((r.wages for r in mine), ZERO)),
                    "amounts": amounts,
                    "total": _q(sum(amounts, ZERO)),
                    "short": any(r.shortfalls for r in mine),
                }
            )
    return out


def group_totals(report: dict) -> list[Optional[Decimal]]:
    out = []
    for g in report["hours_groups"]:
        vals = [group_hours(g, r) for r in report["rows"]]
        vals = [v for v in vals if v is not None]
        out.append(_q(sum(vals, ZERO)) if vals else None)
    return out


def as_json(report: dict) -> dict:
    """The report for the screen: Social Security numbers masked to the
    last four, always (the full number is only ever printed or exported)."""
    rows = member_rows(report)
    num = lambda v: None if v is None else float(v)  # noqa: E731
    from app.services import employee_ssn

    masked_by_emp = {
        r.employee.id: employee_ssn.masked(r.employee.ssn_last_four)
        for r in report["rows"]
    }
    return {
        "local_id": report["local_id"],
        "local_name": report["local_name"],
        "vendor_id": report["vendor_id"],
        "vendor_name": report["vendor_name"],
        "vendor_address": report["vendor_address"],
        "no_office_note": report["no_office_note"],
        "account_number": report["account_number"],
        "month": report["month"],
        "month_words": report["month_words"],
        "basis": report["basis"],
        "basis_words": report["basis_words"],
        "prepared": report["prepared"].isoformat(),
        "runs": [_iso_dates(r) for r in report["runs"]],
        "columns": [
            {
                "fund_id": c["fund_id"],
                "name": c["name"],
                "paid_by": c["paid_by"],
                "paid_by_words": c["paid_by_words"],
                "basis": c["basis"],
                "rate_words": c["rate_words"],
                "total": float(c["total"]),
            }
            for c in report["columns"]
        ],
        "hours_columns": [
            {"title": g["title"], "funds": g["funds"], "key": g["key"]}
            for g in report["hours_groups"]
        ],
        "rows": [
            {
                "kind": r["kind"],
                "employee_id": r["employee_id"],
                "name": r["name"],
                "ssn_masked": (
                    masked_by_emp.get(r["employee_id"], "")
                    if r["kind"] == "line"
                    else ""
                ),
                "member_number": r.get("member_number", ""),
                "classification": r["classification"],
                "hours_worked": float(r["hours_worked"]),
                "hours_reported": [num(h) for h in r["hours_reported"]],
                "wages": float(r["wages"]),
                "amounts": [float(a) for a in r["amounts"]],
                "total": float(r["total"]),
                "short": r["short"],
            }
            for r in rows
        ],
        "hours_reported_totals": [num(h) for h in group_totals(report)],
        "total_hours_worked": float(report["total_hours_worked"]),
        "total_wages": float(report["total_wages"]),
        "total_due": float(report["total_due"]),
        "shortfalls": [_iso_dates(x) for x in report["shortfalls"]],
        "members": report["members"],
        "missing_full_ssn": report["missing_full_ssn"],
        "billing": {
            "billed": float(report["billing"]["billed"]),
            "unbilled": float(report["billing"]["unbilled"]),
            "bills": [
                {**b, "amount": float(b["amount"])} for b in report["billing"]["bills"]
            ],
            "problem": report["billing"]["problem"],
        },
    }


def _iso_dates(d: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, date) else v) for k, v in d.items()}


def csv_text(
    report: dict, ssn_for: Optional[Callable[[Employee], Optional[str]]] = None
) -> str:
    """One row per member line (member and classification), a column per
    fund (named by the fund), plain numbers. Fixed columns first:
    last_name, first_name, ssn, member_number, classification, hours_worked,
    then each Hours reported column (hours_reported, or one named
    "hours_reported: <funds>" per way the funds count hours), gross_wages,
    the funds, total, shortfall."""
    from app.services.csv_export import _SafeWriter

    buf = io.StringIO()
    w = _SafeWriter(buf)
    groups = report["hours_groups"]
    head = ["last_name", "first_name", "ssn", "member_number", "classification"]
    head.append("hours_worked")
    if len(groups) <= 1:
        head.append("hours_reported")
    else:
        head += ["hours_reported: " + ", ".join(g["funds"]) for g in groups]
    head.append("gross_wages")
    head += [c["name"] for c in report["columns"]]
    head += ["total", "shortfall"]
    w.writerow(head)

    def n(v):
        return "" if v is None else f"{_q(v):.2f}"

    for r in member_rows(report, ssn_for):
        if r["kind"] != "line":
            continue
        hours = r["hours_reported"] or [None]
        w.writerow(
            [
                r["last_name"],
                r["first_name"],
                r["ssn"],
                r["member_number"],
                r["classification"],
                n(r["hours_worked"]),
                *[n(h) for h in hours],
                n(r["wages"]),
                *[n(a) for a in r["amounts"]],
                n(r["total"]),
                "yes" if r["short"] else "",
            ]
        )
    return buf.getvalue()


def file_stem(report: dict) -> list:
    return ["Fund-Report", report["local_name"], report["vendor_name"], report["month"]]


def render_html(
    db: Session,
    report: dict,
    ssn_for: Optional[Callable[[Employee], Optional[str]]] = None,
    full_asked: bool = False,
) -> str:
    """The printed report (union_fund_report.html), its fund columns laid
    out by print_bands (portrait, landscape, or landscape in bands that
    repeat the member columns); the footer once, in the flow at the end."""
    from app.services.payroll_documents import employer_block
    from app.services.pdf_service import _render
    from app.services.settings_service import get_all_settings

    settings = get_all_settings(db)
    rows = member_rows(report, ssn_for)
    n_hours = len(report["hours_groups"])
    layout = print_bands(len(report["columns"]), n_hours)
    bands = []
    for b in layout["bands"]:
        bands.append(
            {
                **b,
                "columns": report["columns"][b["start"] : b["end"]],
                "width": band_widths(b, n_hours),
            }
        )
    return _render(
        "union_fund_report.html",
        settings,
        report=report,
        rows=rows,
        employer=employer_block(db),
        hours_totals=group_totals(report),
        landscape=layout["landscape"],
        bands=bands,
        widths={k: v / 100 for k, v in PRINT_WIDTHS.items()},
        full_asked=full_asked,
    )
