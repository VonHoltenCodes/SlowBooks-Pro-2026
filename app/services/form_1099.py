# ============================================================================
# Form 1099-NEC, 1099-MISC and 1096 Service — vendor tax-form generation
# ----------------------------------------------------------------------------
# Sums vendor payments per calendar year and produces:
#   - 1099-NEC data / PDF for each NEC vendor
#   - 1099-MISC data / PDF for each MISC vendor, in the box chosen on the
#     vendor form (Box 1, Rents, when none is)
#   - a 1096 transmittal summary / PDF for each of the two: the IRS takes a
#     separate Form 1096 for each type of form
#
# A vendor crosses the IRS 1099-NEC reporting threshold at $600 of payments
# in a calendar year through 2025, and at $2,000 from 2026 (the One Big
# Beautiful Bill Act, section 70433, for payments made after December 31,
# 2025; indexed for inflation after 2026). Each 1099-MISC box has a
# threshold of its own (MISC_BOXES). A threshold is for each person paid:
# vendor records with one tax ID, the same form and the same box are measured
# against it together (reporting), and each keeps its own form. Vendor
# payments are recorded as BillPayment rows (vendor_id, date, amount),
# register entries naming the vendor and expenses entered for it (Enter
# Expense).
#
# DISCLAIMER: IRS thresholds and form layouts change. Verify against the
# current-year IRS instructions before filing.
# ============================================================================

import re
from datetime import date
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.accounts import Account, AccountType
from app.models.contacts import Vendor
from app.models.bills import BillPayment
from app.models.transactions import Transaction, TransactionLine
from app.services.bank_register import voided_transaction_ids
from app.services.accounting import _q
from app.services.pdf_service import _jinja_env, render_pdf

# IRS 1099-NEC reporting threshold for nonemployee compensation, by the
# year the payments were made.
NEC_THRESHOLD = Decimal("600.00")
NEC_THRESHOLD_2026 = Decimal("2000.00")


def nec_threshold(year: int) -> Decimal:
    """The reporting threshold for payments made in `year`: $600 through
    2025, $2,000 from 2026 (2.31.3). The 2027+ inflation adjustment is
    published by the IRS each fall; until it is, the 2026 figure stands."""
    return NEC_THRESHOLD_2026 if year >= 2026 else NEC_THRESHOLD


def nec_box(year: int) -> str:
    """The box nonemployee compensation is reported in: Box 1 through 2025,
    Box 1a from 2026. The December 2026 revision of Form 1099-NEC, first
    used for 2026, splits Box 1 into 1a (nonemployee compensation), 1b
    (cash tips), 1c (the tipped occupation code) and 1d (overtime), and
    Form 1096 totals boxes 1a and 3. Tips and overtime are not tracked
    for a vendor, so 1b to 1d are left for the filer."""
    return "1a" if year >= 2026 else "1"


# IRS 1099-MISC boxes, by box code: title and reporting thresholds for
# payments made in 2025 and from 2026.
MISC_BOXES: dict[str, dict] = {
    "1": {
        "title": "Rents",
        "threshold_2025": Decimal("600.00"),
        "threshold_2026": Decimal("2000.00"),
    },
    "2": {
        "title": "Royalties",
        "threshold_2025": Decimal("10.00"),
        "threshold_2026": Decimal("10.00"),
    },
    "3": {
        "title": "Other Income",
        "threshold_2025": Decimal("600.00"),
        "threshold_2026": Decimal("2000.00"),
    },
    "5": {
        "title": "Fishing Boat Proceeds",
        "threshold_2025": Decimal("600.00"),
        "threshold_2026": Decimal("0.00"),
    },
    "6": {
        "title": "Medical and Health Care Payments",
        "threshold_2025": Decimal("600.00"),
        "threshold_2026": Decimal("2000.00"),
    },
    "8": {
        "title": "Substitute Payments in Lieu of Dividends or Interest",
        "threshold_2025": Decimal("10.00"),
        "threshold_2026": Decimal("10.00"),
    },
    "9": {
        "title": "Crop Insurance Proceeds",
        "threshold_2025": Decimal("600.00"),
        "threshold_2026": Decimal("2000.00"),
    },
    "10": {
        "title": "Gross Proceeds Paid to an Attorney",
        "threshold_2025": Decimal("600.00"),
        "threshold_2026": Decimal("600.00"),
    },
    "11": {
        "title": "Fish Purchased for Resale",
        "threshold_2025": Decimal("600.00"),
        "threshold_2026": Decimal("600.00"),
    },
    "12": {
        "title": "Section 409A Deferrals",
        "threshold_2025": Decimal("600.00"),
        "threshold_2026": Decimal("2000.00"),
    },
    "15": {
        "title": "Nonqualified Deferred Compensation",
        "threshold_2025": Decimal("600.00"),
        "threshold_2026": Decimal("2000.00"),
    },
}

DEFAULT_MISC_BOX = "1"

# The 1099-MISC boxes that Form 1096 adds up in its own Box 5, from the
# IRS instructions for Form 1096. Boxes 12 and 15 are not among them: their
# forms are counted in Box 3, and their amounts are left out.
FORM_1096_MISC_BOXES = frozenset({"1", "2", "3", "5", "6", "8", "9", "10", "11"})


def normalize_misc_box(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if cleaned not in MISC_BOXES:
        raise ValueError(
            "The 1099-MISC box must be one of 1, 2, 3, 5, 6, 8, 9, 10, 11, 12, 15."
        )
    return cleaned


def clear_misc_box_unless_misc(vendor: Vendor) -> None:
    if (
        not (vendor.is_1099_vendor or vendor.is_1099_eligible)
        or (vendor.vendor_1099_type or "").strip().upper() != "MISC"
    ):
        vendor.vendor_1099_misc_box = None


def _files_misc(vendor: Vendor) -> bool:
    return (
        bool(vendor.is_1099_vendor or vendor.is_1099_eligible)
        and (vendor.vendor_1099_type or "").strip().upper() == "MISC"
    )


def misc_box(vendor: Vendor) -> str:
    box = (vendor.vendor_1099_misc_box or "").strip()
    return box if box in MISC_BOXES else DEFAULT_MISC_BOX


def misc_box_title(box: str) -> str:
    return MISC_BOXES.get(box, MISC_BOXES[DEFAULT_MISC_BOX])["title"]


def misc_threshold(box: str, year: int) -> Decimal:
    entry = MISC_BOXES.get(box, MISC_BOXES[DEFAULT_MISC_BOX])
    return entry["threshold_2026"] if year >= 2026 else entry["threshold_2025"]


def is_1099_vendor():
    """Vendors flagged for 1099 reporting — one rule for the 1099 Summary
    report and the 1099-NEC / 1096. The vendor form's "1099 Vendor: Yes"
    sets is_1099_vendor; this service read is_1099_eligible, which nothing
    sets, so the 1099-NEC listed no vendors (2.17.3, macbase1 F19). The old
    column is still read, so a vendor flagged through it is not dropped."""
    return or_(Vendor.is_1099_vendor.is_(True), Vendor.is_1099_eligible.is_(True))


def clear_type_unless_1099(vendor: Vendor) -> None:
    """A 1099 type describes a 1099 vendor; on any other vendor it is
    cleared rather than kept as a type the forms would never use."""
    if not vendor.is_1099_vendor:
        vendor.vendor_1099_type = None


def _files_nec(vendor: Vendor) -> bool:
    """A 1099-NEC is for nonemployee compensation: NEC vendors, and 1099
    vendors with no type (the default the 1099 Summary shows). MISC, INT
    and DIV payments go on other forms."""
    return (vendor.vendor_1099_type or "NEC").strip().upper() == "NEC"


def _vendor_address(vendor: Vendor) -> str:
    """Format a vendor's mailing address as a single string."""
    parts = []
    if vendor.address1:
        parts.append(vendor.address1)
    if vendor.address2:
        parts.append(vendor.address2)
    locality = " ".join(
        p
        for p in [
            f"{vendor.city}," if vendor.city else "",
            vendor.state or "",
            vendor.zip or "",
        ]
        if p
    ).strip()
    if locality:
        parts.append(locality)
    return ", ".join(parts)


def paid_bill_payments(
    db: Session,
    start: date | None = None,
    end: date | None = None,
    vendor_id: int | None = None,
):
    """The one definition of a bill payment that counts as money paid to a
    vendor: not voided (#287), dated in the range. The 1099 totals below
    and a vendor's payment history (#569) are both built on it; the 1099
    leaves out the ones paid from a card (not_paid_by_card), which the
    history lists and counts. Returns a query, for callers to sum or list."""
    q = db.query(BillPayment).filter(BillPayment.is_voided.isnot(True))
    if start:
        q = q.filter(BillPayment.date >= start)
    if end:
        q = q.filter(BillPayment.date <= end)
    if vendor_id is not None:
        q = q.filter(BillPayment.vendor_id == vendor_id)
    return q


def not_paid_by_card():
    """The bill payments a 1099 counts: those whose Pay From account is not
    a credit card (#1756), as reportable_amount has it for register entries.
    The card processor reports a card payment on a 1099-K. The account
    decides, not the Method, which is only a word on the payment; Pay From
    left blank is paid from Checking, and counts."""
    cards = select(Account.id).where(Account.bank_kind == "credit_card")
    return or_(
        BillPayment.pay_from_account_id.is_(None),
        BillPayment.pay_from_account_id.not_in(cards),
    )


def register_entries(
    db: Session,
    start: date | None = None,
    end: date | None = None,
    vendor_id: int | None = None,
) -> list[tuple]:
    """The register entries that name a vendor (#590, and bank-feed lines
    added to one, #491), oldest first, as (transaction, amount paid, voided).
    Only a bank_entry carries a vendor, so a transfer is never here. The
    amount is what left the bank or card: money out positive, a refund
    back negative."""
    q = db.query(Transaction).filter(
        Transaction.vendor_id.isnot(None), Transaction.source_type == "bank_entry"
    )
    if vendor_id is not None:
        q = q.filter(Transaction.vendor_id == vendor_id)
    if start:
        q = q.filter(Transaction.date >= start)
    if end:
        q = q.filter(Transaction.date <= end)
    txns = q.order_by(Transaction.date, Transaction.id).all()
    voided = voided_transaction_ids(db, [t.id for t in txns])
    out = []
    for t in txns:
        bank = next((ln for ln in t.lines if ln.account and ln.account.bank_kind), None)
        if bank is None:
            continue
        paid = Decimal(str(bank.credit or 0)) - Decimal(str(bank.debit or 0))
        out.append((t, paid, t.id in voided))
    return out


def reportable_amount(t: Transaction) -> Decimal | None:
    """What a register entry adds to a vendor's 1099-NEC, or None when it
    adds nothing. Only an entry paid from a bank account counts: a card
    charge is reported by the card processor on a 1099-K. And only the
    entry's expense and cost-of-goods lines count, not the bank amount, so
    a payment to A/P, sales tax or a loan is not income to the vendor and
    a split counts its expense part. A refund nets off (a credit line)."""
    banks = [ln.account for ln in t.lines if ln.account and ln.account.bank_kind]
    if not banks or any(a.bank_kind == "credit_card" for a in banks):
        return None
    return _purchases(t)


def _purchases(t: Transaction) -> Decimal:
    """The entry's expense and cost-of-goods lines, a credit netting off."""
    return sum(
        (
            Decimal(str(ln.debit or 0)) - Decimal(str(ln.credit or 0))
            for ln in t.lines
            if ln.account
            and ln.account.account_type in (AccountType.EXPENSE, AccountType.COGS)
        ),
        Decimal("0"),
    )


def register_payment_totals(db: Session, year: int) -> dict[int, Decimal]:
    """Sum the year's register entries per vendor (see reportable_amount),
    voided ones left out: the second source of money paid to a vendor
    beside bill payments."""
    totals: dict[int, Decimal] = {}
    for t, _paid, voided in register_entries(db, date(year, 1, 1), date(year, 12, 31)):
        amount = None if voided else reportable_amount(t)
        if amount is not None:
            totals[t.vendor_id] = totals.get(t.vendor_id, Decimal("0")) + amount
    return totals


def direct_expenses(
    db: Session,
    start: date | None = None,
    end: date | None = None,
    vendor_id: int | None = None,
) -> list[tuple]:
    """The expenses entered for a vendor (Enter Expense), oldest first, as
    (transaction, voided). An expense keeps its vendor in source_id. The
    1099 totals and a vendor's payment history (#569) both read it."""
    q = db.query(Transaction).filter(
        Transaction.source_type == "expense", Transaction.source_id.isnot(None)
    )
    if vendor_id is not None:
        q = q.filter(Transaction.source_id == vendor_id)
    if start:
        q = q.filter(Transaction.date >= start)
    if end:
        q = q.filter(Transaction.date <= end)
    q = q.options(selectinload(Transaction.lines).joinedload(TransactionLine.account))
    txns = q.order_by(Transaction.date, Transaction.id).all()
    voided = voided_transaction_ids(db, [t.id for t in txns])
    return [(t, t.id in voided) for t in txns]


def expense_payment_totals(db: Session, year: int) -> dict[int, Decimal]:
    """Sum the year's expenses per vendor (#1814), voided ones left out: the
    third source of money paid to a vendor. The account decides, as it does
    for a bill payment: one paid from a credit card is on the processor's
    1099-K, and one paid from any other account, petty cash included, counts
    by its expense and cost-of-goods lines."""
    totals: dict[int, Decimal] = {}
    for t, voided in direct_expenses(db, date(year, 1, 1), date(year, 12, 31)):
        if voided or any(
            ln.account and ln.account.bank_kind == "credit_card" for ln in t.lines
        ):
            continue
        totals[t.source_id] = totals.get(t.source_id, Decimal("0")) + _purchases(t)
    return totals


def vendor_payment_totals(db: Session, year: int) -> dict[int, Decimal]:
    """Sum payments per vendor for the given calendar year: bill payments
    not paid from a card, plus register entries that name the vendor (#590)
    and expenses entered for it (#1814).

    The one total of what a vendor was paid in a year. The 1099-NEC, the
    1096 and the 1099 Summary all read it (#1801): the summary used to add
    up what each payment was applied to bills, which left the unapplied
    part of a payment out and disagreed with the form. A 1099 reports what
    was paid, applied to a bill or not."""
    rows = (
        paid_bill_payments(db, date(year, 1, 1), date(year, 12, 31))
        .filter(not_paid_by_card())
        .with_entities(BillPayment.vendor_id, func.sum(BillPayment.amount))
        .group_by(BillPayment.vendor_id)
        .all()
    )
    totals = {vid: _q(total) for vid, total in rows if vid is not None}
    for more in (register_payment_totals(db, year), expense_payment_totals(db, year)):
        for vid, paid in more.items():
            totals[vid] = _q(totals.get(vid, Decimal("0")) + paid)
    return totals


_vendor_payment_totals = vendor_payment_totals  # its name before #1801


def _payee(vendor: Vendor) -> tuple | None:
    """(tax ID, form, box): what two vendor records must share to be counted
    together. None for one that is never counted with another: a tax ID that
    is blank or not nine digits (one typed masked, "applied for", all
    zeros), or a type SlowBooks Pro prints no form for (INT, DIV)."""
    digits = re.sub(r"\D", "", vendor.tax_id or "")
    if len(digits) != 9 or not digits.strip("0"):
        return None
    if _files_misc(vendor):
        return digits, "MISC", misc_box(vendor)
    return (digits, "NEC", None) if _files_nec(vendor) else None


def _threshold(vendor: Vendor, year: int) -> Decimal:
    if _files_misc(vendor):
        return misc_threshold(misc_box(vendor), year)
    return nec_threshold(year)


def _meets(vendor: Vendor, paid: Decimal, year: int) -> bool:
    """Whether `paid` is reportable for the vendor: at or over its form's
    threshold, and over zero (Box 5 has a $0 threshold from 2026)."""
    return paid > 0 and paid >= _threshold(vendor, year)


def _payee_groups(vendors, totals: dict[int, Decimal]) -> list[list[Vendor]]:
    """The 1099 vendors paid in the year that are one payee: each group of
    two or more records with the same _payee."""
    groups: dict[tuple, list[Vendor]] = {}
    for vendor in vendors:
        key = _payee(vendor)
        if key is not None and totals.get(vendor.id):
            groups.setdefault(key, []).append(vendor)
    return [group for group in groups.values() if len(group) > 1]


def reporting(vendors, totals: dict[int, Decimal], year: int) -> dict[int, dict]:
    """{vendor id: {"reportable", "with_others"}} for the year's 1099
    vendors: the one rule for the 1099-NEC, the 1099-MISC, their 1096s and
    the 1099 Summary.

    The instructions ask for a form "for each person in the course of your
    business" paid the threshold, so vendor records that are one payee are
    added together. `with_others` is True when a record is reportable only
    because of that. A record paid nothing, or refunded more than it was
    paid, has no form of its own."""
    zero = Decimal("0.00")
    together: dict[int, Decimal] = {}
    for group in _payee_groups(vendors, totals):
        paid = sum((totals[v.id] for v in group), zero)
        together.update({v.id: paid for v in group})
    out = {}
    for vendor in vendors:
        own = totals.get(vendor.id, zero)
        alone = _meets(vendor, own, year)
        joined = own > 0 and _meets(vendor, together.get(vendor.id, zero), year)
        out[vendor.id] = {
            "reportable": alone or joined,
            "with_others": joined and not alone,
        }
    return out


def counted_together(
    vendors, totals: dict[int, Decimal], year: int, form: str | None = None
) -> list[str]:
    """One sentence per payee with several vendor records: which were counted
    together toward the threshold, and why. `form` is "NEC" or "MISC", None
    for both. A box with no threshold needs none."""
    out = []
    for group in _payee_groups(vendors, totals):
        first = group[0]
        misc = _files_misc(first)
        threshold = _threshold(first, year)
        if not threshold or form not in (None, "MISC" if misc else "NEC"):
            continue
        ordered = sorted(group, key=lambda v: ((v.name or "").lower(), v.id))
        said = [f"{v.name} ({_dollars(totals[v.id])})" for v in ordered]
        names = ", ".join(said[:-1]) + " and " + said[-1]
        box = misc_box(first)
        where = (
            f"1099-MISC Box {box}, {misc_box_title(box)}" if misc else "the 1099-NEC"
        )
        paid = sum((totals[v.id] for v in group), Decimal("0.00"))
        out.append(
            f"{names} have the same tax ID, so they are counted together for "
            f"{where}: {_dollars(paid)} against the {_dollars(threshold)} "
            "threshold, which is for each person paid, not each vendor record. "
            + (
                "Each gets its own form with its own amount."
                if _meets(first, paid, year)
                or any(_meets(v, totals[v.id], year) for v in group)
                else "Together they are under it, so no form is due."
            )
        )
    return sorted(out, key=str.lower)


def _dollars(amount: Decimal) -> str:
    return f"-${-amount:,.2f}" if amount < 0 else f"${amount:,.2f}"


def all_1099_vendors(db: Session) -> list[Vendor]:
    """Every 1099 vendor, active or not: an inactive one was still paid."""
    return db.query(Vendor).filter(is_1099_vendor()).order_by(Vendor.name).all()


def counted_together_notes(db: Session, year: int, form: str) -> list[str]:
    """counted_together for one form, from the year's books."""
    return counted_together(
        all_1099_vendors(db), vendor_payment_totals(db, year), year, form
    )


def compute_1099_data(db: Session, year: int) -> list[dict]:
    """Return 1099-NEC data for every 1099 vendor paid nonemployee
    compensation (see is_1099_vendor and _files_nec).

    One dict per eligible vendor with vendor id, name, address, tax_id, the
    total amount paid in `year`, whether they cross that year's reporting
    threshold (`reportable`, see reporting and nec_threshold), and whether a
    W-9 is on file. `with_others` is there, True, only on a vendor over it
    together with other records of the same payee.
    """
    totals = _vendor_payment_totals(db, year)
    vendors = all_1099_vendors(db)
    status = reporting(vendors, totals, year)

    results: list[dict] = []
    for vendor in filter(_files_nec, vendors):
        total = totals.get(vendor.id, Decimal("0.00"))
        results.append(
            {
                "vendor_id": vendor.id,
                "name": vendor.name,
                "company": vendor.company,
                "address": _vendor_address(vendor),
                "tax_id": vendor.tax_id,
                "total_paid": total,
                "reportable": status[vendor.id]["reportable"],
                "w9_on_file": bool(vendor.w9_on_file),
                "year": year,
                **_with_others(status[vendor.id]),
            }
        )
    return results


def _with_others(status: dict) -> dict:
    return {"with_others": True} if status["with_others"] else {}


def compute_1096(db: Session, year: int) -> dict:
    """1096 transmittal summary: count and total of reportable 1099-NEC forms."""
    data = compute_1099_data(db, year)
    reportable = [d for d in data if d["reportable"]]
    total = sum((d["total_paid"] for d in reportable), Decimal("0.00"))
    return {
        "year": year,
        "form_count": len(reportable),
        "total_amount": _q(total),
    }


def generate_1099_nec_pdf(db: Session, year: int, vendor_id: int, payer: dict) -> bytes:
    """Render a 1099-NEC PDF for a single vendor.

    `payer` is a company-info dict (name / address / ein), read defensively.
    """
    record = next(
        (d for d in compute_1099_data(db, year) if d["vendor_id"] == vendor_id),
        None,
    )
    if record is None:
        raise ValueError(f"Vendor {vendor_id} is not 1099-eligible or does not exist")

    template = _jinja_env.get_template("form_1099nec.html")
    html_str = template.render(
        rec=record,
        payer=payer,
        year=year,
        threshold=nec_threshold(year),
        nec_box=nec_box(year),
    )
    return render_pdf(html_str)


def generate_1096_pdf(db: Session, year: int, payer: dict) -> bytes:
    """Render a 1096 transmittal-summary PDF for the given year."""
    summary = compute_1096(db, year)
    reportable = [d for d in compute_1099_data(db, year) if d["reportable"]]

    template = _jinja_env.get_template("form_1096.html")
    html_str = template.render(
        summary=summary,
        vendors=reportable,
        counted_together=counted_together_notes(db, year, "NEC"),
        payer=payer,
        year=year,
        threshold=nec_threshold(year),
    )
    return render_pdf(html_str)


def compute_1099_misc_data(db: Session, year: int) -> list[dict]:
    """Return 1099-MISC data for every MISC vendor (see is_1099_vendor and
    _files_misc), in the shape of compute_1099_data plus the vendor's MISC
    box, its title, and that box's reporting threshold for `year`.

    `reportable` needs a payment over zero as well as at or above the box's
    threshold: a box whose 2026 threshold is $0 (Box 5) would otherwise
    report a vendor paid nothing. `with_others` is as compute_1099_data has it.
    """
    totals = vendor_payment_totals(db, year)
    vendors = all_1099_vendors(db)
    status = reporting(vendors, totals, year)

    results: list[dict] = []
    for vendor in filter(_files_misc, vendors):
        box = misc_box(vendor)
        thresh = misc_threshold(box, year)
        total = totals.get(vendor.id, Decimal("0.00"))
        results.append(
            {
                "vendor_id": vendor.id,
                "name": vendor.name,
                "company": vendor.company,
                "address": _vendor_address(vendor),
                "tax_id": vendor.tax_id,
                "total_paid": float(total),
                "reportable": status[vendor.id]["reportable"],
                "w9_on_file": bool(vendor.w9_on_file),
                "year": year,
                "misc_box": box,
                "box_title": misc_box_title(box),
                "threshold": float(thresh),
                **_with_others(status[vendor.id]),
            }
        )
    return results


def compute_1096_misc(db: Session, year: int) -> dict:
    """1096 transmittal summary for 1099-MISC: the count of every reportable
    form (Box 3), and the total of those in the boxes Form 1096 adds up
    (Box 5, see FORM_1096_MISC_BOXES)."""
    reportable = [d for d in compute_1099_misc_data(db, year) if d["reportable"]]
    total = sum(
        (
            Decimal(str(r["total_paid"]))
            for r in reportable
            if r["misc_box"] in FORM_1096_MISC_BOXES
        ),
        Decimal("0.00"),
    )
    return {
        "year": year,
        "form_count": len(reportable),
        "total_amount": float(total.quantize(Decimal("0.01"))),
    }


def generate_1099_misc_pdf(
    db: Session, year: int, vendor_id: int, payer: dict
) -> bytes:
    """Render a 1099-MISC PDF for a single vendor.

    `payer` is a company-info dict (name / address / ein), read defensively.
    """
    record = next(
        (d for d in compute_1099_misc_data(db, year) if d["vendor_id"] == vendor_id),
        None,
    )
    if record is None:
        raise ValueError(
            f"Vendor {vendor_id} is not a 1099-MISC vendor or does not exist"
        )

    template = _jinja_env.get_template("form_1099misc.html")
    html_str = template.render(
        rec=record, payer=payer, year=year, threshold=record["threshold"]
    )
    return render_pdf(html_str)


def generate_1096_misc_pdf(db: Session, year: int, payer: dict) -> bytes:
    """Render a 1096 transmittal-summary PDF for the 1099-MISC forms of `year`."""
    summary = compute_1096_misc(db, year)
    reportable = [d for d in compute_1099_misc_data(db, year) if d["reportable"]]

    left_out = [d for d in reportable if d["misc_box"] not in FORM_1096_MISC_BOXES]

    template = _jinja_env.get_template("form_1096misc.html")
    html_str = template.render(
        summary=summary,
        recipients=reportable,
        left_out_count=len(left_out),
        left_out_total=sum(
            (Decimal(str(d["total_paid"])) for d in left_out), Decimal("0.00")
        ),
        counted_together=counted_together_notes(db, year, "MISC"),
        payer=payer,
        year=year,
    )
    return render_pdf(html_str)
