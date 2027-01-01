# ============================================================================
# Form history — what a generated tax form was, and whether it still matches
# the books (issue #263).
#
# A document_audits row holds the hash a W-2, W-3, 940 or 941 carried in its
# footer. Check re-figures that form from today's books, hashes it the same
# way the form did (form_content_hash) and compares: the same hash means the
# pay runs behind the form are as they were; a different one means they
# changed after it was generated. A voided pay run in the form's period is
# said as well.
#
# The hash covers the employer block (company name, address, EIN) as well as
# the figures, so a form generated before the company was renamed differs
# although no pay run moved (#678). Before blaming the pay runs, Check walks
# the employer settings back through the audit log and tries each earlier
# block with today's figures: when one reproduces the hash, the sentence says
# the company details on the form changed and the figures are as they were.
# ============================================================================

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.document_audit import DocumentAudit
from app.models.payroll import Employee, PayRun, PayRunStatus, PayStub
from app.models.settings import DEFAULT_SETTINGS, Settings
from app.services.document_audit import form_content_hash
from app.services.payroll_documents import (
    EMPLOYER_SETTING_KEYS,
    employer_block_from,
)
from app.services.settings_service import get_all_settings
from app.services.tax_forms.form_940 import (
    compute_940,
    with_line_8_accrued,
    without_lines_4_to_6,
)
from app.services.tax_forms.form_941 import (
    compute_941,
    without_line_1,
    without_months,
)
from app.services.tax_forms.w2_w3 import compute_w2, compute_w3
from app.services.w2_box12 import ENTERED_CODES, without_box12, without_entered

FORM_NAMES = {"w2": "W-2", "w3": "W-3", "940": "Form 940", "941": "Form 941"}

# the keys the forms write: emp42-yr2026 (W-2), yr2026 (W-3, 940), yr2026-q3 (941)
_W2_KEY = re.compile(r"^emp(\d+)-yr(\d{4})$")
_YEAR_KEY = re.compile(r"^yr(\d{4})$")
_QUARTER_KEY = re.compile(r"^yr(\d{4})-q([1-4])$")


def _parse(audit: DocumentAudit) -> Optional[dict]:
    """The form's coordinates from its key, or None for a key the forms
    don't write."""
    key = audit.doc_key or ""
    if audit.doc_type == "w2":
        m = _W2_KEY.match(key)
        return {"employee_id": int(m.group(1)), "year": int(m.group(2))} if m else None
    if audit.doc_type in ("w3", "940"):
        m = _YEAR_KEY.match(key)
        return {"year": int(m.group(1))} if m else None
    if audit.doc_type == "941":
        m = _QUARTER_KEY.match(key)
        return {"year": int(m.group(1)), "quarter": int(m.group(2))} if m else None
    return None


def _period(parsed: dict) -> tuple[date, date]:
    """The pay dates the form covers: a quarter for the 941, else the year."""
    year = parsed["year"]
    if "quarter" in parsed:
        q = parsed["quarter"]
        start = date(year, 3 * (q - 1) + 1, 1)
        after = date(year + 1, 1, 1) if q == 4 else date(year, 3 * q + 1, 1)
        return start, after - timedelta(days=1)
    return date(year, 1, 1), date(year, 12, 31)


def describe(db: Session, audit: DocumentAudit) -> tuple[str, str]:
    """("W-2", "Jonah Pike, 2026"), ("Form 941", "2026 Q3"), ("W-3", "2026")
    — the form and whom or when it is for. A W-2 whose employee is gone
    says so."""
    form = FORM_NAMES.get(audit.doc_type, audit.doc_type)
    parsed = _parse(audit)
    if not parsed:
        return form, audit.doc_key or ""
    if "employee_id" in parsed:
        emp = db.query(Employee).filter(Employee.id == parsed["employee_id"]).first()
        who = (
            emp.full_name
            if emp
            else f"employee #{parsed['employee_id']} (no longer on file)"
        )
        return form, f"{who}, {parsed['year']}"
    if "quarter" in parsed:
        return form, f"{parsed['year']} Q{parsed['quarter']}"
    return form, str(parsed["year"])


def _voided_runs(db: Session, parsed: dict) -> int:
    """Pay runs voided in the form's period — for a W-2, the employee's."""
    start, end = _period(parsed)
    q = db.query(PayRun.id).filter(
        PayRun.status == PayRunStatus.VOID,
        PayRun.pay_date >= start,
        PayRun.pay_date <= end,
    )
    if "employee_id" in parsed:
        q = q.join(PayStub, PayStub.pay_run_id == PayRun.id).filter(
            PayStub.employee_id == parsed["employee_id"]
        )
    return q.distinct().count()


# how far back through the settings audit log Check looks for an earlier
# employer block: plenty for renames, bounded for a long-lived file
_EMPLOYER_HISTORY_LIMIT = 500

# what each employer-block field is called in the sentence
_EMPLOYER_FIELD_NAMES = {
    "name": "company name",
    "ein": "EIN",
    "address": "address",
    "city": "address",
    "state": "address",
    "zip": "address",
    "phone": "phone number",
    "email": "email address",
}


def _earlier_employer_blocks(db: Session, settings_now: dict) -> list[dict]:
    """Every employer block the company had before today's, newest first,
    rebuilt by undoing the audit log's changes to the employer settings one
    at a time. Empty when the log has none."""
    keys = set(EMPLOYER_SETTING_KEYS)
    key_of = {
        row.id: row.key
        for row in db.query(Settings.id, Settings.key).filter(Settings.key.in_(keys))
    }
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.table_name == "settings")
        .order_by(AuditLog.id.desc())
        .limit(_EMPLOYER_HISTORY_LIMIT)
        .all()
    )
    state = dict(settings_now)
    current = employer_block_from(state)
    blocks: list[dict] = []
    for log in logs:
        old = log.old_values if isinstance(log.old_values, dict) else {}
        new = log.new_values if isinstance(log.new_values, dict) else {}
        key = key_of.get(log.record_id) or old.get("key") or new.get("key")
        if key not in keys:
            continue
        key_of.setdefault(log.record_id, key)
        if log.action == "INSERT":
            # before the row existed the setting read as its default
            state[key] = DEFAULT_SETTINGS.get(key)
        elif log.action in ("UPDATE", "DELETE") and "value" in old:
            state[key] = old["value"]
        else:
            continue
        block = employer_block_from(state)
        if block != current and block not in blocks:
            blocks.append(block)
    return blocks


def _changed_employer_fields(then: dict, now: dict) -> str:
    """ "company name and EIN" — what differs between two employer blocks."""
    names: list[str] = []
    for field, label in _EMPLOYER_FIELD_NAMES.items():
        if (then.get(field) or "") != (now.get(field) or "") and label not in names:
            names.append(label)
    if not names:
        return "company details"
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def _line_1_since(figures: dict) -> str:
    """What line 1 says now that a 941 generated before #1752 did not: it
    printed everyone paid in the quarter. Empty when the two are the same
    number, as the form then reads as it did."""
    then, now = figures["num_employees"], figures["line_1_employees"]
    if then == now:
        return ""
    return (
        "SlowBooks Pro counts line 1 differently now: employees on the payroll "
        "for the pay period that includes the 12th of the quarter's last month, "
        f"which is {now}. It was generated with everyone paid in the quarter, "
        f"which is {then}."
    )


def _line_2_since(then: dict, now: dict) -> str:
    """What a 941 says now that line 2 leaves out the employees' pre-tax
    deductions, as W-2 box 1 does."""
    return (
        "SlowBooks Pro figures line 2 differently now: the wages in box 1 of the "
        f"W-2s, which is ${now['total_wages']:,.2f}. It was generated with "
        "employees' pre-tax deductions, such as 401(k) deferrals, still in line "
        f"2, which is ${then['total_wages']:,.2f}. If it was filed, check whether "
        "a corrected form is needed."
    )


def _line_8_since(now: dict) -> str:
    """What a 940 says now that line 8 is the form's own arithmetic (#1925).
    Empty when the paychecks accrued the same amount, as the form then reads
    as it did."""
    then = now["futa_tax_accrued"]
    if then == now["total_futa_tax"]:
        return ""
    said = (
        "SlowBooks Pro figures line 8 differently now: line 7 times 0.006, "
        f"rounded once, which is ${now['total_futa_tax']:,.2f}. It was generated "
        "with the FUTA tax of each paycheck, each rounded to the cent, added "
        f"up, which is ${then:,.2f}."
    )
    if "total_futa_tax_after_adjustments" in now:
        line_12 = now["total_futa_tax_after_adjustments"]
        said += (
            f" Line 12 follows line 8: it is ${line_12:,.2f}, and was "
            f"${then + now['credit_reduction']:,.2f}."
        )
    return said


def _lines_3_4_since(then: dict, now: dict, line_8: str = "") -> str:
    """What a 940 says now that lines 3 and 4 have what the employer paid
    into employees' benefits. `line_8` is what is said of line 8, if it
    moved: the tax is then not said to be the same."""
    paid = now["total_payments"] - then["total_payments"]
    same = (
        "The taxable wages are the same."
        if line_8
        else "The taxable wages and the tax are the same."
    )
    return (
        "Lines 3 and 4 now also have what the company paid into employees' "
        f"benefits, such as a 401(k) match: ${paid:,.2f} on each, which the form "
        f"was generated without. {same}"
    )


def _lines_4_to_6_since(now: dict, line_8: str = "") -> str:
    """What a 940 says now that lines 4 and 5 are figured apart. Empty when
    both are zero, as the form then reads as it did. `line_8` is what is said
    of line 8, if it moved: no tax is then said to be unchanged."""
    if not now["exempt_payments"]:
        return ""
    no_tax = "" if line_8 else " No tax on the form changes."
    return (
        "The form now has lines 4, 5 and 6 apart and names the boxes to check on "
        "line 4. It was generated with lines 4 and 5 as one figure on line 4: "
        f"re-figured today, line 4 is ${now['line_4_exempt_payments']:,.2f} and "
        f"line 5 is ${now['line_5_over_wage_base']:,.2f}.{no_tax}"
    )


def _generated_without(doc_type: str, form: str, figures: dict, before: dict) -> list:
    """Today's figures as earlier releases had them, newest first: each with
    what the form has gained since left out, and the sentence that says so.
    `before` is the form with its lines figured as the releases before it
    figured them; the same as `figures` when these books show no difference."""
    if doc_type == "941":
        out = []
        since = ""
        if before != figures:
            since = _line_2_since(before, figures)
            out.append((before, since))
        no_months = without_months(before)
        months = (
            "The form now also lists the tax by month (line 16), which it was "
            "generated without. No tax on the form changes."
        )
        line_1 = _line_1_since(figures)
        return out + [
            (no_months, f"{since} {months}".strip()),
            (
                without_line_1(no_months),
                " ".join(said for said in (since, line_1, months) if said),
            ),
        ]
    if doc_type == "940":
        # Every 940 generated before #1925 had line 8 as what the paychecks
        # accrued: each earlier shape is tried with line 8 that way, and the
        # sentence says so when the two differ on these books.
        line_8 = _line_8_since(figures)
        accrued = with_line_8_accrued(figures)
        before = with_line_8_accrued(before)
        one_line = without_lines_4_to_6(accrued)
        lines = _lines_4_to_6_since(figures, line_8)
        out = [(accrued, line_8), (one_line, f"{line_8} {lines}".strip())]
        if before != one_line:
            lines_3_4 = _lines_3_4_since(before, figures, line_8)
            out.append((before, f"{line_8} {lines_3_4} {lines}".strip()))
        return out
    no_box12 = without_box12(figures)
    if no_box12 is None:
        return []
    out = []
    # A W-2 generated before an amount was entered for it (#1924: box 12
    # code TT) matches with that amount left out.
    codes = [
        ln["code"] for ln in figures.get("box12") or [] if ln["code"] in ENTERED_CODES
    ]
    entered = ""
    if codes:
        entered = (
            f"Re-figured today the {form} also has an amount in box 12 under "
            f"code {' and '.join(codes)}, entered after it was generated. If it "
            "was given to the employee or filed, check whether a corrected "
            "form is needed."
        )
        out.append((without_entered(figures), entered))
        if no_box12 == out[0][0]:
            return out  # no other box 12 amount to leave out
    benefits = (
        f"Re-figured today the {form} also has box 12 amounts, from the W-2 "
        "box 12 codes on the benefit codes, which it was generated without. "
        "If it was filed, check whether a corrected form is needed."
    )
    if codes:
        benefits += (
            f" It also has an amount under code {' and '.join(codes)}, entered "
            "after it was generated."
        )
    return out + [(no_box12, benefits)]


def recheck(db: Session, audit: DocumentAudit) -> dict:
    """Re-figure the form from today's books and compare its hash with the
    one it was generated with. `matches` is None when it cannot be
    re-figured (the employee is gone, or the key isn't a form's)."""
    form, subject = describe(db, audit)
    parsed = _parse(audit)
    out = {
        "id": audit.id,
        "form": form,
        "subject": subject,
        "generated_hash": audit.content_hash,
        "current_hash": None,
        "matches": None,
        "voided_runs": 0,
        "message": "",
    }
    if not parsed:
        out["message"] = f"Cannot be re-figured: {form} is not a form this page knows."
        return out
    if "employee_id" in parsed:
        emp = db.query(Employee).filter(Employee.id == parsed["employee_id"]).first()
        if not emp:
            out["message"] = (
                f"Cannot be re-figured: the employee the {form} for "
                f"{parsed['year']} was for is no longer on file."
            )
            return out

    def figure(legacy: bool) -> dict:
        if "employee_id" in parsed:
            return compute_w2(db, parsed["year"], parsed["employee_id"], legacy=legacy)
        if audit.doc_type == "w3":
            return compute_w3(db, parsed["year"], legacy=legacy)
        if audit.doc_type == "940":
            return compute_940(db, parsed["year"], legacy=legacy)
        return compute_941(db, parsed["year"], parsed["quarter"], legacy=legacy)

    settings_now = get_all_settings(db)
    company = employer_block_from(settings_now)
    figures = figure(False)
    current = form_content_hash(company, figures)
    matches = current == audit.content_hash
    # A W-2 or W-3 generated without boxes 12 and 13 (#1728: before benefit
    # codes had a box 12 code) matches with those boxes left out: the pay
    # runs behind it did not move, and the sentence says what is new.
    # A 941 generated before it had the tax by month (#1753), or before line
    # 1 had its own count (#1752), matches the same way, with them left out.
    # So does one generated before line 2 followed box 1 of the W-2, and a
    # 940 generated before lines 3 and 4 had the employer's benefit payments,
    # or before lines 4 and 5 were figured apart, or before line 8 was line
    # 7 times 0.006 (#1925).
    earlier = []
    if not matches:
        before = figures
        if audit.doc_type == "941":
            before = compute_941(
                db, parsed["year"], parsed["quarter"], pretax_on_line_2=True
            )
        elif audit.doc_type == "940":
            before = compute_940(db, parsed["year"], employer_paid=False)
        earlier = _generated_without(audit.doc_type, form, figures, before)
    since = ""  # what the form has now that it was generated without
    for then, sentence in earlier:
        if form_content_hash(company, then) == audit.content_hash:
            matches, since = True, sentence
            break
    # A form generated before 2.29.0 was figured the earlier way (each
    # paycheck's gross toward the wage bases, one state line, the 2026
    # Social Security base for every year). Figured that way from today's
    # books it still matches when nothing behind it changed; the sentence
    # then says today's figures differ, which may call for a corrected form.
    figured_then = False
    legacy = None
    if not matches:
        legacy = figure(True)
        if audit.doc_type == "940":
            # before 2.29.0 line 8 was what the paychecks accrued (#1925)
            legacy = with_line_8_accrued(legacy)
        if form_content_hash(company, legacy) == audit.content_hash:
            matches = figured_then = True
    # Not the figures but the employer block (#678): the same figures with
    # the company as it read earlier reproduce the hash.
    employer_then = None
    if not matches:
        for block in _earlier_employer_blocks(db, settings_now):
            if form_content_hash(block, figures) == audit.content_hash:
                employer_then = block
                break
            for then, sentence in earlier:
                if form_content_hash(block, then) == audit.content_hash:
                    employer_then, since = block, sentence
                    break
            if employer_then is not None:
                break
            if form_content_hash(block, legacy) == audit.content_hash:
                employer_then, figured_then = block, True
                break
    voided = _voided_runs(db, parsed)
    out.update(current_hash=current, matches=matches, voided_runs=voided)
    out["figured_before_2_29"] = figured_then
    out["employer_changed"] = employer_then is not None
    # the row says when, in the reader's own time; the sentence says who
    by = f" by {audit.username}" if audit.username else ""
    figured_differently = (
        "SlowBooks Pro figures this form "
        "differently now (each paycheck's taxable wages, after Section 125 "
        "and the like, toward the wage bases; the year's own Social Security "
        "wage base; one state line per state), and re-figured today it comes "
        "out differently. If it was filed, check whether a corrected form is "
        "needed."
    )
    if employer_then is not None:
        fields = _changed_employer_fields(employer_then, company)
        out["message"] = (
            f"No longer matches: the {fields} on the {form} for {subject} "
            f"changed after it was generated{by}; the figures are as they were."
        )
        if figured_then:
            out["message"] += " " + figured_differently
        elif since:
            out["message"] += " " + since
    elif figured_then:
        out["message"] = (
            f"Matches the books: the pay runs behind the {form} for {subject} are "
            f"as they were when it was generated{by}. " + figured_differently
        )
    elif since:
        out["message"] = (
            f"Matches the books: the pay runs behind the {form} for {subject} are "
            f"as they were when it was generated{by}. " + since
        )
    elif out["matches"]:
        out["message"] = (
            f"Matches the books: re-figured today, the {form} for {subject} comes "
            f"out the same as when it was generated{by}."
        )
    else:
        letters = (
            ", or a benefit code's W-2 box 12 code,"
            if earlier and audit.doc_type in ("w2", "w3")
            else ""
        )
        if audit.doc_type == "w2" and any(
            ln["code"] in ENTERED_CODES for ln in figures.get("box12") or []
        ):
            # an amount entered for the employee and the year (#1924)
            letters = (
                ", or a benefit code's W-2 box 12 code or the amount entered "
                "for box 12 code TT,"
            )
        if audit.doc_type == "940" and figures["line_4_boxes"]:
            letters = ", or a benefit code's name or settings,"
        out["message"] = (
            f"No longer matches: re-figured today, the {form} for {subject} comes "
            f"out differently from when it was generated{by} — the pay runs "
            f"behind it{letters} changed after that."
        )
    if voided:
        runs = "1 pay run" if voided == 1 else f"{voided} pay runs"
        verb = "was" if voided == 1 else "were"
        out["message"] += f" {runs} in its period {verb} voided."
    return out
