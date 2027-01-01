# ============================================================================
# Bills (Accounts Payable) — enter bills from vendors, track payables
# Feature 1: DR Expense, CR AP (2000) on create; DR AP, CR Bank on payment
# ============================================================================

from app.services.terminology import said
from app.services import whole_quantities
from app.routes._print import print_html
from decimal import Decimal

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from app.services.record_version import SaveGuard
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload, selectinload

from app.database import get_db
from app.routes._helpers import clamp_pagination, reject_null_updates
from app.routes.invoices.helpers import _due_date_from_terms, refuse_due_before_date
from app.models.bills import Bill, BillLine, BillStatus
from app.models.contacts import Vendor
from app.models.items import Item
from app.models.job_costing import Equipment
from app.models.purchase_orders import PurchaseOrder, PurchaseOrderLine
from app.schemas.bills import (
    BillCreate,
    BillHoldRequest,
    BillLineCreate,
    BillResponse,
    BillUpdate,
    VendorCompliance,
)
from app.services.accounting import (
    _q,
    create_journal_entry,
    compute_line_totals,
    refuse_total_past_column,
    get_ap_account_id,
    reversing_lines,
)
from app.services import pending_attachments
from app.services.audit import audited_bulk_delete
from app.services.bill_holds import clean_reason
from app.services import program_holds
from app.services.compliance import vendor_compliance
from app.services.early_pay_discounts import discounted_on
from app.services.payment_terms import (
    DocumentTerms,
    document_due_date,
    picked_term_id,
    retie,
)
from app.services.closing_date import check_closing_date
from app.services.job_costing import line_cost_type
from app.services.request_utils import content_disposition
from app.services.purchase_posting import (
    expense_account_for,
    spread,
    unit_cost_with_tax,
    use_tax_for,
    use_tax_lines,
    use_tax_rate,
    use_tax_rate_warnings,
)
from app.services.stored_figures import settled

router = APIRouter(prefix="/api/bills", tags=["bills"])


@router.get("", response_model=list[BillResponse])
def list_bills(
    vendor_id: int = None,
    status: str = None,
    open_only: bool = False,
    search: str = None,
    skip: int = 0,
    limit: int = 500,
    db: Session = Depends(get_db),
):
    """Newest first, a page at a time (500 by default, at most 1,000).
    search: the bills whose number or vendor's name holds the words, so a
    picker can reach one older than its newest page (#1848).
    open_only: the bills that can still be paid or credited (unpaid or
    partial, with a balance due), filtered here so an old unpaid bill is
    never lost behind the newest page (issue #191)."""
    skip, limit = clamp_pagination(skip, limit)
    # Eager-load vendor + lines so a 500-row list doesn't fire 1001
    # follow-up SELECTs through BillResponse.model_validate.
    q = db.query(Bill).options(
        joinedload(Bill.vendor),
        selectinload(Bill.lines),
    )
    if vendor_id:
        q = q.filter(Bill.vendor_id == vendor_id)
    if status:
        q = q.filter(Bill.status == status)
    if open_only:
        q = q.filter(
            Bill.status.in_((BillStatus.UNPAID, BillStatus.PARTIAL)),
            Bill.balance_due > 0,
        )
    if search and search.strip():
        like = f"%{search.strip()}%"
        q = q.filter(
            or_(
                Bill.bill_number.ilike(like),
                Bill.vendor.has(Vendor.name.ilike(like)),
            )
        )
    bills = q.order_by(Bill.date.desc(), Bill.id.desc()).offset(skip).limit(limit).all()
    results = []
    # the discounts taken, one query for the page (not one a row)
    terms_reader = DocumentTerms(db, "bill").prefetch(bills)
    # the paperwork facts behind a suggested hold (#1569), for the page
    facts = program_holds.standing_facts(db, bills)
    # a carried-over bill is told apart once for the page (one lookup)
    from app.services.qbo_export_import import is_carried_payable

    try:
        carried_ap = get_ap_account_id(db)
    except Exception:
        carried_ap = None
    for b in bills:
        resp = BillResponse.model_validate(b)
        terms_reader.fill(resp, b)
        if b.vendor:
            resp.vendor_name = b.vendor.name
            resp.vendor_compliance = VendorCompliance(**vendor_compliance(b.vendor))
        resp.hold_suggestions = program_holds.suggestions_for(b, facts.get(b.id, []))
        resp.carried_over = bool(
            carried_ap is not None and is_carried_payable(db, b, carried_ap)
        )
        results.append(resp)
    return results


def _suggest(db: Session, resp: BillResponse, bill: Bill) -> BillResponse:
    """The bill's suggested holds from the paperwork (#1569), and whether
    the QuickBooks Online carry-over made it (#713)."""
    facts = program_holds.standing_facts(db, [bill]).get(bill.id, [])
    resp.hold_suggestions = program_holds.suggestions_for(bill, facts)
    from app.services.qbo_export_import import is_carried_payable

    resp.carried_over = is_carried_payable(db, bill)
    return resp


@router.get("/{bill_id}", response_model=BillResponse)
def get_bill(bill_id: int, db: Session = Depends(get_db)):
    bill = db.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")
    resp = BillResponse.model_validate(bill)
    DocumentTerms(db, "bill").fill(resp, bill)
    if bill.vendor:
        resp.vendor_name = bill.vendor.name
        resp.vendor_compliance = VendorCompliance(**vendor_compliance(bill.vendor))
    return _suggest(db, resp, bill)


def _bill_html(db: Session, bill_id: int) -> tuple[Bill, str]:
    from app.services.pdf_service import _render
    from app.services.settings_service import get_all_settings

    bill = db.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")
    from app.services.payment_terms import (
        document_discount_line,
        document_discount_taken,
    )

    from app.services import item_custom_fields

    settings = get_all_settings(db)
    return bill, _render(
        "bill_pdf.html",
        settings,
        bill=bill,
        # the item's Code and custom fields that print under a line (#2015):
        # empty unless a box is ticked in Settings
        line_item_fields=item_custom_fields.line_item_fields(
            settings, "bill", bill.lines
        ),
        discount_line=document_discount_line(bill),
        # the discount already taken, shown in place of the offer (#664)
        discount_taken=document_discount_taken(db, bill),
    )


@router.get("/{bill_id}/pdf")
def bill_pdf(bill_id: int, db: Session = Depends(get_db)):
    """The bill as a PDF. Save PDF on the bill's view opened this URL long
    before it existed, and got a JSON "Not Found" (skytech W-M8)."""
    from app.services.pdf_service import render_pdf

    bill, html_str = _bill_html(db, bill_id)
    return Response(
        content=render_pdf(html_str),
        media_type="application/pdf",
        headers={
            # The bill number is the vendor's own invoice number — anything
            # can be in it, and it lands in a header.
            "Content-Disposition": content_disposition(
                f"Bill_{bill.bill_number or 'bill'}.pdf"
            )
        },
    )


@router.get("/{bill_id}/print-preview")
def bill_print_preview(bill_id: int, db: Session = Depends(get_db)):
    """The bill as a page that opens the print dialog."""
    _, html_str = _bill_html(db, bill_id)
    return HTMLResponse(content=print_html(html_str))


def _default_bill_number(db: Session, vendor: Vendor, date) -> str:
    """'20260902-GK' for Gin Kee on 2026-09-02; '-2', '-3' … when that
    vendor already has a bill under the same generated number."""
    # the same base the check memo reads as "no reference" (#800)
    from app.services.check_memo import generated_bill_number_base

    base = generated_bill_number_base(vendor.name, date)
    taken = {
        row[0]
        for row in db.query(Bill.bill_number)
        .filter(Bill.vendor_id == vendor.id, Bill.bill_number.like(f"{base}%"))
        .all()
    }
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


def _line_equipment(db: Session, n: int, line_data, booked: dict):
    """The unit a bill line is coded to (#1568): the one it sends, else the
    one its stored line had. A unit that is not on the list is refused."""
    fields = getattr(line_data, "model_fields_set", set())
    if "equipment_id" in fields:
        eq_id = line_data.equipment_id
    else:
        eq_id = booked.get(getattr(line_data, "id", None))
    if eq_id is not None and db.get(Equipment, eq_id) is None:
        raise HTTPException(
            status_code=422,
            detail=f"Line {n}: equipment #{eq_id} is not on the equipment list.",
        )
    return eq_id


def _post_bill_lines(
    db: Session,
    bill: Bill,
    vendor: Vendor,
    lines,
    tax_amount: Decimal,
    total: Decimal,
    doc_rate,
    txn_date,
    existing_transaction=None,
    retainage_held: Decimal = Decimal("0"),
    booked_use_tax_rates=None,
    booked_accounts=None,
    booked_equipment=None,
):
    """Write the bill's lines, post its journal (DR each line's account or
    Inventory, CR Accounts Payable) and record its inventory receipts. Used
    by create and, with `existing_transaction`, by an edit that re-posts
    the same journal (#225), so both post exactly the same way.

    `booked_use_tax_rates` (an edit's): the use-tax rate each of the bill's
    lines accrued at before the edit, by line id. A line sent with its id
    keeps its own rate wherever it sits now; a new line, or one that had
    none, accrues at today's setting.

    `booked_accounts` (an edit's): the account each of the bill's lines was
    saved on, by line id. A line sent with its id and that account keeps it
    even when it is a control a new line is refused (#785).

    `booked_equipment` (an edit's): the unit each of the bill's lines was
    coded to, by line id (#1568). A line sent with its id and no
    equipment_id keeps its unit, so a form that does not draw the column
    leaves it alone; one that sends equipment_id sets it (null clears it)."""
    from app.services.currency import convert_lines

    booked_use_tax_rates = booked_use_tax_rates or {}
    booked_accounts = booked_accounts or {}
    booked_equipment = booked_equipment or {}

    # A missing Accounts Payable account is the first thing to say (#119),
    # ahead of anything about one line.
    ap_id = get_ap_account_id(db)

    # Phase 11: track which lines are inventory receipts so we can write
    # InventoryMovement rows after the JE posts.
    from app.services.inventory_service import (
        get_inventory_asset_account_id,
        record_purchase,
    )

    inv_receipts = []  # [(item, quantity, unit_cost, line number), ...]

    # Round per line so stored BillLine.amount matches compute_line_totals
    # and the JE debit lands on the same cents as the rounded AP credit.
    amounts = [_q(Decimal(str(ln.quantity)) * Decimal(str(ln.rate))) for ln in lines]
    # Tax on a purchase is part of what the lines cost: each line's debit
    # carries its share, and nothing is posted to Sales Tax Payable.
    tax_shares = spread(tax_amount, amounts)

    journal_lines = []
    for i, line_data in enumerate(lines):
        amt = amounts[i]
        # The line's cost type, validated and filled from the code when blank.
        eff_cost_type = line_cost_type(db, line_data.cost_code_id, line_data.cost_type)
        item = None
        if line_data.item_id:
            item = db.query(Item).filter(Item.id == line_data.item_id).first()

        # Phase 11: for inventory-tracked items, the DR side goes to the
        # Inventory Asset account (NOT the expense account). The item will
        # move to COGS only when it's sold.
        if item and item.track_inventory:
            posting_acct = get_inventory_asset_account_id(db, item)
            if not posting_acct:
                # AUDIT FIX: don't silently drop the DR side when we can't
                # find an inventory asset account. Refuse the bill with a
                # clear error so the operator can fix the item's
                # asset_account_id or seed #1300.
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Item '{item.name}' is inventory-tracked but has no "
                        "asset_account_id and no account #1300 (Inventory) is "
                        "seeded. Either set the item's inventory asset account "
                        "or add the Inventory account to the chart of accounts."
                    ),
                )
            if line_data.quantity > 0:
                inv_receipts.append(
                    (
                        item,
                        Decimal(str(line_data.quantity)),
                        # unit cost from the bill, with the line's tax share
                        unit_cost_with_tax(
                            amt, tax_shares[i], line_data.quantity, line_data.rate
                        ),
                        i + 1,
                    )
                )
        elif amt > 0 or line_data.account_id:
            posting_acct = expense_account_for(
                db,
                line_no=i + 1,
                description=line_data.description,
                account_id=line_data.account_id,
                item=item,
                vendor=vendor,
                cost_code_id=line_data.cost_code_id,
                cost_type=eff_cost_type,
                refuse_controls=True,
                kept_account_id=booked_accounts.get(getattr(line_data, "id", None)),
            )
        else:
            # A description-only line (no amount) posts nothing; keep the
            # account it would have used when there is one.
            posting_acct = (item.expense_account_id if item else None) or (
                vendor.default_expense_account_id
            )

        equipment_id = _line_equipment(db, i + 1, line_data, booked_equipment)
        bill_line = BillLine(
            bill_id=bill.id,
            item_id=line_data.item_id,
            account_id=posting_acct,
            description=line_data.description,
            quantity=line_data.quantity,
            rate=line_data.rate,
            amount=amt,
            job_id=line_data.job_id,
            class_id=line_data.class_id,
            cost_code_id=line_data.cost_code_id,
            cost_type=eff_cost_type,
            purchase_order_line_id=getattr(line_data, "purchase_order_line_id", None),
            equipment_id=equipment_id,
            function=line_data.function,
            is_billable=line_data.is_billable,
            use_tax=getattr(line_data, "use_tax", None),
            line_order=i,
        )
        db.add(bill_line)

        if amt > 0 and posting_acct:
            journal_lines.append(
                {
                    "account_id": posting_acct,
                    "debit": amt + tax_shares[i],
                    "credit": Decimal("0"),
                    "description": line_data.description or "",
                    "job_id": line_data.job_id,
                    "class_id": line_data.class_id,
                    "cost_code_id": line_data.cost_code_id,
                    "cost_type": eff_cost_type,
                    # the unit rides to the journal line, and to its use tax
                    "equipment_id": equipment_id,
                    "is_billable": line_data.is_billable,
                    # absent = default from the fund; explicit null = unassigned
                    **(
                        {"function": line_data.function}
                        if "function" in line_data.model_fields_set
                        else {}
                    ),
                }
            )
            # Use tax a "contractor pays" job owes on the line (construction).
            if not (item and item.track_inventory):
                job_id = line_data.job_id or bill.job_id
                booked = booked_use_tax_rates.get(getattr(line_data, "id", None))
                ut_rate = booked if booked is not None else use_tax_rate(db)
                accrual = use_tax_for(
                    db,
                    amount=amt,
                    job_id=job_id,
                    cost_type=eff_cost_type,
                    bill_taxed=tax_amount > 0,
                    use_tax=getattr(line_data, "use_tax", None),
                    rate=ut_rate,
                )
                if accrual:
                    bill_line.use_tax_rate = ut_rate
                journal_lines.extend(
                    use_tax_lines(db, journal_lines[-1], accrual, job_id, ut_rate)
                )

    # Credit AP for the net; any retainage held rides on Retainage Payable
    # (2050) instead, so Pay Bills pays only the net (#553). #555 releases it
    # with a debit to 2050.
    if ap_id and journal_lines:
        journal_lines.append(
            {
                "account_id": ap_id,
                "debit": Decimal("0"),
                "credit": _q(total - retainage_held),
                "description": f"Bill {bill.bill_number} - {vendor.name}",
            }
        )
        if retainage_held and retainage_held > 0:
            from app.services.accounting import ensure_construction_accounts

            retainage_acct = ensure_construction_accounts(db)["2050"]
            journal_lines.append(
                {
                    "account_id": retainage_acct.id,
                    "debit": Decimal("0"),
                    "credit": retainage_held,
                    "description": f"Retainage held - {bill.bill_number}",
                    "job_id": bill.job_id,  # so release (#576) can find it by job
                }
            )
        txn = create_journal_entry(
            db,
            txn_date,
            f"Bill {bill.bill_number} - {vendor.name}",
            convert_lines(journal_lines, doc_rate),
            source_type="bill",
            source_id=bill.id,
            class_id=bill.class_id,
            job_id=bill.job_id,
            existing_transaction=existing_transaction,
        )
        bill.transaction_id = txn.id

    # Phase 11: record inventory movements (no additional JE — the bill's
    # existing JE already debits the Inventory Asset account for these lines;
    # a receipt into a count below zero posts what the hole cost under the
    # bill, W-60). The memo names the line, so a reversal can name the
    # receipt it reverses (W-68).
    for item, qty, unit_cost, line_no in inv_receipts:
        record_purchase(
            db,
            item,
            quantity=qty,
            unit_cost=unit_cost,
            source_type="bill",
            source_id=bill.id,
            memo=f"Bill {bill.bill_number} line {line_no}",
            post_journal=False,
            txn_date=txn_date,
        )
    return inv_receipts


BILL_NUMBER_INDEX = "uq_bills_vendor_bill_number"


def _flush_number(db: Session, number: str) -> None:
    """Write the bill's number now, so a second sign-in saving the same
    vendor's same number at the same moment meets the unique index here
    and gets the 409 the check above gives (#501): the check is a read, and
    two reads can both find nothing on PostgreSQL before either writes."""
    try:
        db.flush()
    except IntegrityError as exc:
        text = str(exc.orig)
        if (
            BILL_NUMBER_INDEX not in text
            and "bills.vendor_id, bills.bill_number" not in text
        ):
            raise
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=said("Bill number {!r} already exists for this vendor", number),
        )


def _reject_po_line_links(lines) -> None:
    """A bill line's purchase_order_line_id is set only when a commitment is
    converted (#553); a hand-entered or edited bill may not claim one, or the
    void path would hand dollars back to a commitment it never billed."""
    if any(getattr(ln, "purchase_order_line_id", None) is not None for ln in lines):
        raise HTTPException(
            status_code=422,
            detail="purchase_order_line_id is set by converting a commitment, "
            "not on a bill entered or edited by hand.",
        )


def _linked_amounts(lines, from_request: bool) -> dict[int, Decimal]:
    """Dollars per commitment line a set of bill lines draws on. Request lines
    carry quantity x rate; stored lines carry the amount."""
    out: dict[int, Decimal] = {}
    for ln in lines:
        link = getattr(ln, "purchase_order_line_id", None)
        if link is None:
            continue
        amt = (
            _q(Decimal(str(ln.quantity)) * Decimal(str(ln.rate)))
            if from_request
            else _q(Decimal(str(ln.amount or 0)))
        )
        out[link] = out.get(link, Decimal("0")) + amt
    return out


def _resync_po_status(db: Session, po_ids) -> None:
    """Set each commitment's status from what its lines have billed (#553):
    nothing billed reopens it, something left is partial, all billed closes
    it. DRAFT and RECEIVED are never walked back."""
    from app.models.purchase_orders import POStatus, PurchaseOrder

    for po_id in po_ids:
        po = db.get(PurchaseOrder, po_id)
        if not po or po.status in (POStatus.DRAFT, POStatus.RECEIVED):
            continue
        billed = sum(
            (Decimal(str(ln.billed_amount or 0)) for ln in po.lines), Decimal("0")
        )
        remaining = any(
            Decimal(str(ln.amount or 0)) - Decimal(str(ln.billed_amount or 0)) > 0
            for ln in po.lines
        )
        if billed <= 0:
            po.status = POStatus.SENT
        elif remaining:
            po.status = POStatus.PARTIAL
        else:
            po.status = POStatus.CLOSED


def enter_bill(data: BillCreate, db: Session) -> Bill:
    """A new bill, posted and flushed; the caller commits. What the bill
    form saves (create_bill), and what a deal's closing enters with its own
    entry, all or nothing (#1696)."""
    check_closing_date(db, data.date)
    _reject_po_line_links(data.lines)
    # a whole-only item's quantity (#1885)
    whole_quantities.refuse_fractional_lines(db, data.lines)
    # files attached on the form before this save (#796): checked before
    # anything is written, attached with the bill below
    pending = pending_attachments.take(db, data.pending_attachments)

    vendor = db.query(Vendor).filter(Vendor.id == data.vendor_id).first()
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")

    # The bill number is the VENDOR's invoice number (the scan pre-fills it
    # when the receipt prints one). A receipt with no number shouldn't block
    # the entry: fall back to date + vendor initials, suffixed if that
    # vendor already has one for the day.
    bill_number = (data.bill_number or "").strip()
    if not bill_number:
        bill_number = _default_bill_number(db, vendor, data.date)
    data.bill_number = bill_number

    # Reject duplicate vendor + bill_number combos. Vendors typically use a
    # monotonically-increasing invoice number; receiving the same one twice is
    # almost always a re-entry mistake, and accepting it silently produces
    # duplicate payables and double-counted expenses. (Scoped to the vendor:
    # two different vendors can both send invoice 111.)
    dup = (
        db.query(Bill)
        .filter(Bill.vendor_id == data.vendor_id, Bill.bill_number == bill_number)
        .first()
    )
    if dup:
        raise HTTPException(
            status_code=409,
            detail=said(
                "Bill number {!r} already exists for this vendor (bill #{})",
                bill_number,
                dup.id,
            ),
        )

    # Terms the caller didn't send are the vendor's (Blue Heron is Net 15;
    # Enter Bill used to make it Net 30 — macbase1 F11). The due date follows
    # the terms by the same rule invoices use, so "Due on Receipt" is due the
    # day of the bill rather than 30 days later.
    terms = data.terms
    if "terms" not in data.model_fields_set or not (terms or "").strip():
        terms = vendor.terms or "Net 30"
    # An explicit pick of a list entry (#664): validated before anything is
    # written.
    term_id = picked_term_id(db, terms, data.payment_term_id)
    # A due date the person set (#1496) is the bill's; without one it
    # follows the terms. One set before the bill date is refused, as an
    # invoice's is.
    due_date = data.due_date or _due_date_from_terms(db, data.date, terms)
    if data.due_date is not None:
        refuse_due_before_date(data.date, data.due_date, "bill")

    # A new bill has no lines yet for an id to point at.
    if any(ln.id is not None for ln in data.lines):
        raise HTTPException(
            status_code=422,
            detail="A new bill has no lines yet; send its lines without an id.",
        )
    subtotal, tax_amount, total = compute_line_totals(data.lines, data.tax_rate)
    refuse_total_past_column(subtotal, tax_amount, total)
    if total <= 0:
        raise HTTPException(
            status_code=400,
            detail=(
                "A bill must be for more than zero. Enter the amount the "
                "vendor charged, or its quantity and rate, on at least one line."
            ),
        )

    # Retainage held by hand (#553): between zero and the subtotal.
    retainage_held = _q(data.retainage_held or 0)
    if retainage_held > subtotal:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Retainage held ({retainage_held:.2f}) cannot exceed the "
                f"subtotal ({subtotal:.2f})."
            ),
        )

    from app.services.currency import resolve_rate

    doc_currency, doc_rate = resolve_rate(db, data.currency, data.exchange_rate)

    bill = Bill(
        bill_number=data.bill_number,
        currency=doc_currency,
        exchange_rate=doc_rate,
        vendor_id=data.vendor_id,
        date=data.date,
        due_date=due_date,
        terms=terms,
        payment_term_id=term_id,
        ref_number=data.ref_number,
        po_id=data.po_id,
        subtotal=subtotal,
        tax_rate=data.tax_rate,
        tax_amount=tax_amount,
        total=total,
        retainage_held=retainage_held,
        retainage_manual="retainage_held" in data.model_fields_set,
        lien_waiver_status=data.lien_waiver_status,
        on_hold=bool(data.on_hold),
        hold_reason=clean_reason(data.hold_reason) if data.on_hold else None,
        # a hold sent with the bill is the person's own
        hold_placed_by=None,
        class_id=data.class_id,
        job_id=data.job_id,
        notes=data.notes,
    )
    db.add(bill)
    _flush_number(db, bill.bill_number)

    _post_bill_lines(
        db,
        bill,
        vendor,
        data.lines,
        tax_amount,
        total,
        doc_rate,
        data.date,
        retainage_held=retainage_held,
    )
    db.flush()
    pending_attachments.bind(db, pending, "bill", bill.id)
    # a Sub's new bill a paperwork fact stands for is held at once when the
    # company lets SlowBooks Pro hold bills (#1569)
    program_holds.place(db, [bill])
    return bill


@router.post("", response_model=BillResponse, status_code=201)
def create_bill(data: BillCreate, db: Session = Depends(get_db)):
    bill = enter_bill(data, db)
    db.commit()
    db.refresh(bill)
    vendor = bill.vendor
    resp = BillResponse.model_validate(bill)
    DocumentTerms(db, "bill").fill(resp, bill)
    resp.vendor_name = vendor.name
    resp.vendor_compliance = VendorCompliance(**vendor_compliance(vendor))
    resp.warnings = use_tax_rate_warnings(db, bill)
    return _suggest(db, resp, bill)


@router.put("/{bill_id}", response_model=BillResponse)
def update_bill(
    bill_id: int,
    data: BillUpdate,
    db: Session = Depends(get_db),
    request: Request = None,
    guard: SaveGuard = Depends(),
):
    """Edit a posted bill the way an invoice is edited (#225): the header,
    the lines, or both. The journal keeps its identity and is re-posted
    through create's own path; an inventory line's earlier receipt is
    reversed and the new quantity received, so the stock ledger nets to
    the edit. A voided bill, a total below what's been paid, a posting in
    a completed reconciliation, and a date in a closed period are each
    refused before anything is written."""
    bill = db.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")
    if bill.status == BillStatus.VOID:
        raise HTTPException(status_code=400, detail="Cannot edit a voided bill")
    guard.check(db, bill)
    if _changes_the_posting(bill, data):
        _refuse_a_closings_bill(db, bill, "changed")
    # A converted bill's lines keep their link to the commitment line they
    # draw on (#553); an edit may carry those links, never invent a new one.
    old_links = _linked_amounts(bill.lines, from_request=False)
    # a whole-only item's quantity (#1885): a line sent back as it was
    # saved stands, and so do the bill's own lines when none are sent
    whole_quantities.refuse_fractional_lines(db, data.lines or (), bill.lines)
    if data.lines is not None:
        stray = {
            ln.purchase_order_line_id
            for ln in data.lines
            if ln.purchase_order_line_id is not None
        } - set(old_links)
        if stray:
            raise HTTPException(
                status_code=422,
                detail="purchase_order_line_id is set by converting a commitment, "
                "not on a bill entered or edited by hand.",
            )
    # Lien waiver and payment hold are metadata, not postings: saving only
    # those moves no money, so they are allowed on a closed-period bill.
    if data.model_fields_set - {"lien_waiver_status", "on_hold", "hold_reason"}:
        check_closing_date(db, bill.date)

    # The edit form sends a cleared number as null; the generate step below
    # fills it in, so it is the one NOT NULL column null may reach.
    sent_fields = data.model_dump(exclude_unset=True, exclude={"lines"})
    # A null rate keeps the bill's rate, as it always has (the re-post
    # below took the stored one); the column is NOT NULL now (#1366).
    if "tax_rate" in sent_fields and sent_fields["tax_rate"] is None:
        del sent_fields["tax_rate"]
    update_data = reject_null_updates(
        Bill, sent_fields, allow_null=("bill_number", "hold_reason")
    )
    # a discount taken under its terms and date keeps them (#664)
    from app.services.early_pay_discounts import refuse_moving_its_terms

    refuse_moving_its_terms(db, bill, update_data, "bill")
    # A payment hold (#1555): a paid bill has nothing left to hold, and a
    # bill not on hold keeps no reason for one.
    if update_data.get("on_hold") and not bill.on_hold:
        _refuse_hold_on(bill)
        # a hold a person puts on is the person's (#1569)
        bill.hold_placed_by = None
        bill.hold_facts = None
    if "hold_reason" in update_data:
        update_data["hold_reason"] = clean_reason(update_data["hold_reason"])
    if bill.on_hold and "on_hold" in update_data and not update_data["on_hold"]:
        # released by an edit: the same rules as Release hold (#1569)
        _release_by_person(request, db, bill)
    elif (
        program_holds.placed_by_program(bill)
        and "hold_reason" in update_data
        and update_data["hold_reason"] != bill.hold_reason
    ):
        # a person rewording SlowBooks Pro's hold makes it theirs; a token
        # may not, or it could release it as its own next
        _refuse_token_on_program_hold(request, bill)
        bill.hold_placed_by = None
        bill.hold_facts = None
    if not update_data.get("on_hold", bill.on_hold):
        if "hold_reason" in update_data or bill.hold_reason is not None:
            update_data["hold_reason"] = None
    # A retainage the request names is set by hand from here on: later edits
    # of the lines, tax or date keep it instead of re-deriving it (#597).
    if "retainage_held" in update_data:
        update_data["retainage_manual"] = True

    vendor = bill.vendor
    if "vendor_id" in update_data and update_data["vendor_id"] != bill.vendor_id:
        vendor = db.query(Vendor).filter(Vendor.id == update_data["vendor_id"]).first()
        if not vendor:
            raise HTTPException(status_code=404, detail="Vendor not found")

    # A renumbered bill: the vendor's invoice number, blank → generated, and
    # never a second copy of one the vendor already has (as on create).
    new_date = update_data.get("date") or bill.date
    # A due date sent with the edit is kept as sent (#1496), so it may not
    # fall before the date the bill has after the edit.
    if update_data.get("due_date") is not None:
        refuse_due_before_date(new_date, update_data["due_date"], "bill")
    if "bill_number" in update_data:
        number = (update_data["bill_number"] or "").strip()
        if not number:
            number = _default_bill_number(db, vendor, new_date)
        update_data["bill_number"] = number
    number = update_data.get("bill_number", bill.bill_number)
    if number != bill.bill_number or vendor.id != bill.vendor_id:
        dup = (
            db.query(Bill)
            .filter(
                Bill.vendor_id == vendor.id,
                Bill.bill_number == number,
                Bill.id != bill.id,
            )
            .first()
        )
        if dup:
            raise HTTPException(
                status_code=409,
                detail=said(
                    "Bill number {!r} already exists for this vendor (bill #{})",
                    number,
                    dup.id,
                ),
            )

    date_changed = new_date != bill.date

    if "currency" in update_data or "exchange_rate" in update_data:
        from app.services.currency import resolve_rate

        currency = update_data.get("currency", bill.currency)
        # A new currency cannot inherit the previous currency's rate.
        rate = update_data.get(
            "exchange_rate",
            bill.exchange_rate if currency == bill.currency else None,
        )
        update_data["currency"], update_data["exchange_rate"] = resolve_rate(
            db, currency, rate
        )

    repost_fields = {
        "tax_rate",
        "currency",
        "exchange_rate",
        "class_id",
        "job_id",
        "vendor_id",
        "bill_number",
        "retainage_held",  # moves the A/P vs 2050 split (#553)
    }
    needs_repost = data.lines is not None or any(
        key in update_data and update_data[key] != getattr(bill, key)
        for key in repost_fields
    )
    # A bill the QuickBooks Online import carried onto 2000 has no posting of
    # its own: its balance is the history's. An edit of its lines or amount
    # would move the A/P aging without moving 2000, so they stay as they
    # came (#713, as #704 keeps a carried invoice's); the rest edits as on any
    # bill, with nothing posted.
    from app.services.qbo_export_import import (
        carried_bill_edit_refusal,
        is_carried_payable,
    )

    if is_carried_payable(db, bill):
        refusal = carried_bill_edit_refusal(bill, data, update_data)
        if refusal:
            raise HTTPException(status_code=409, detail=refusal)
        needs_repost = False

    # A retainage release bill (#555) debits 2050, not an expense account; a
    # re-post would put its line on the vendor's default expense instead.
    if needs_repost and (bill.retainage_released or 0) > 0:
        raise HTTPException(
            status_code=409,
            detail="A retainage release bill can't be re-lined; void it and "
            "release again.",
        )

    # The lines to post: the ones sent, else the bill's own. A header-only
    # edit that re-posts (a class, a job, a new vendor or number, the tax
    # rate, the currency) passed the stored ORM lines to _post_bill_lines,
    # which reads request lines (model_fields_set): a 500 for any such edit
    # sent without its lines. They are copied into the request shape here,
    # before their rows are deleted below, and posted as they are stored.
    if data.lines is not None:
        effective_lines = data.lines
    else:
        effective_lines = []
        for ln in sorted(bill.lines, key=lambda x: (x.line_order or 0, x.id)):
            fields = dict(
                item_id=ln.item_id,
                account_id=ln.account_id,
                job_id=ln.job_id,
                class_id=ln.class_id,
                cost_code_id=ln.cost_code_id,
                cost_type=ln.cost_type,
                # Keep the commitment back-link across a repost (#553), so a
                # later void still restores the PO line's billed_amount.
                purchase_order_line_id=ln.purchase_order_line_id,
                equipment_id=ln.equipment_id,
                is_billable=bool(ln.is_billable),
                use_tax=ln.use_tax,
                id=ln.id,
                description=ln.description,
                # the stored Decimals, not a float round trip (everything
                # below reads them through Decimal(str(...)))
                quantity=ln.quantity if ln.quantity is not None else Decimal("1"),
                rate=ln.rate if ln.rate is not None else Decimal("0"),
                line_order=ln.line_order or 0,
            )
            # A stored function is sent; none stored is left unsent, so the
            # journal line takes its fund's default function, as it did when
            # the bill was entered and as the form's own edit does.
            if ln.function is not None:
                fields["function"] = ln.function
            effective_lines.append(BillLineCreate.model_construct(**fields))
    amount_paid = bill.amount_paid or Decimal("0")
    retally: dict[int, Decimal] = {}
    # Bill job costs (#1206): a line billed to the customer comes back
    # still billable, on its job and for no less than is billed, and the
    # bill stays in the company's currency; checked here, before anything
    # is torn down.
    from app.services import job_cost_billing

    billed_cost_plan: list[dict] = []
    if needs_repost:
        tax_rate = data.tax_rate if data.tax_rate is not None else bill.tax_rate
        subtotal, tax_amount, total = compute_line_totals(effective_lines, tax_rate)
        billed_cost_plan = job_cost_billing.plan_bill_edit(
            db,
            bill,
            effective_lines,
            update_data.get("job_id", bill.job_id),
            tax_amount=tax_amount,
            currency=update_data.get("currency", bill.currency),
        )
        # the same refusal create gives, before anything is torn down: a
        # figure past the money column would otherwise be stored as it came
        refuse_total_past_column(subtotal, tax_amount, total)
        if total <= 0:
            raise HTTPException(
                status_code=400,
                detail=(
                    "A bill must be for more than zero. Enter the amount the "
                    "vendor charged, or its quantity and rate, on at least one line."
                ),
            )
        if total < amount_paid:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Bill total cannot be less than the amount already paid "
                    f"({amount_paid:.2f}{discounted_on(db, bill, 'bill')}). Void the "
                    "payment first, or keep the "
                    "total at least that much."
                ),
            )
        # Retainage held (#553) stays between zero and the subtotal, and what
        # is left payable after it cannot fall below what has been paid.
        # Checked here, before anything is torn down, so a bad edit mutates
        # nothing.
        retainage_held = _q(update_data.get("retainage_held", bill.retainage_held) or 0)
        # A bill converted from a commitment with a retainage rate follows its
        # lines: held is the rate on the new subtotal, unless the request names
        # an amount or one was set by hand earlier (retainage_manual, #597).
        # The flag, not a comparison with the old figure, decides: after the
        # commitment's rate changes, the stored figure is no longer the rate
        # on the old subtotal, yet it was never set by hand.
        if (
            "retainage_held" not in update_data
            and bill.po_id
            and not bill.retainage_manual
        ):
            from app.models.purchase_orders import PurchaseOrder

            po = db.get(PurchaseOrder, bill.po_id)
            if po and po.retainage_pct:
                rate = Decimal(str(po.retainage_pct)) / Decimal("100")
                retainage_held = _q(subtotal * rate)
        if retainage_held > subtotal:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Retainage held ({retainage_held:.2f}) cannot exceed the "
                    f"subtotal ({subtotal:.2f})."
                ),
            )
        if _q(total - retainage_held) < amount_paid:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Retainage held ({retainage_held:.2f}) would leave less "
                    f"than the {amount_paid:.2f} already paid. Lower the "
                    "retainage or void the payment first."
                ),
            )
        # Re-tally the commitment (#553): what these lines draw on replaces
        # what the old ones did, and may not pass a line's scheduled value.
        # Locked and checked here so a refused edit moves nothing.
        new_links = _linked_amounts(effective_lines, from_request=True)
        # A draft drew nothing on the commitment (it posts nothing, and the
        # commitment's billed figures leave it out, #1586): saving it posts
        # it, so its lines now draw their whole amounts.
        drawn = {} if bill.status == BillStatus.DRAFT else old_links
        retally: dict[int, Decimal] = {}
        for link in set(drawn) | set(new_links):
            delta = new_links.get(link, Decimal("0")) - drawn.get(link, Decimal("0"))
            if delta == 0:
                continue
            poline = (
                db.query(PurchaseOrderLine)
                .filter(PurchaseOrderLine.id == link)
                .with_for_update()
                .first()
            )
            if not poline:
                continue
            billed = _q(Decimal(str(poline.billed_amount or 0))) + delta
            if billed > _q(Decimal(str(poline.amount or 0))):
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"That edit bills {billed:.2f} against "
                        f"'{poline.description or 'a line'}', more than its "
                        f"{_q(Decimal(str(poline.amount or 0))):.2f} on the commitment."
                    ),
                )
            retally[link] = max(Decimal("0"), billed)

    # Check every posting before any state moves (as the invoice edit does).
    from app.models.transactions import Transaction
    from app.services.bank_posting import assert_not_reconciled

    txn = db.get(Transaction, bill.transaction_id) if bill.transaction_id else None
    if (needs_repost or date_changed) and txn:
        assert_not_reconciled(txn)
    if date_changed:
        check_closing_date(db, new_date)
        if txn:
            check_closing_date(db, txn.date)

    # The old receipts come out and the new lines go in (below): a net take
    # past what is on hand is said in the response, or refused with the
    # setting on, the way a sale past the stock is (W-67), before anything
    # is written.
    stock_warnings: list[str] = []
    if needs_repost:
        from app.routes.invoices.helpers import warn_or_refuse_shorts
        from app.services.inventory_hooks import oversold_by_reversal

        stock_warnings = warn_or_refuse_shorts(
            db, oversold_by_reversal(db, bill, effective_lines), "edit"
        )

    renumbered = number != bill.bill_number or vendor.id != bill.vendor_id
    terms_before = bill.terms
    # An explicit pick goes through picked_term_id below, not straight onto
    # the column, so a bad one is refused (#664).
    pick = update_data.pop("payment_term_id", None)
    for key, val in update_data.items():
        setattr(bill, key, val)
    if renumbered:
        _flush_number(db, number)
    # Terms the person changed tie the bill to the entry they name now
    # (#664); the same terms sent back leave it as it was saved.
    terms_changed = retie(db, bill, terms_before)
    # An explicit pick ties it even when its text is the entry's own name,
    # so a legacy bill can finally follow a term added since (#664).
    if pick is not None:
        bill.payment_term_id = picked_term_id(db, bill.terms, pick)

    # Terms or date changed (or a pick) without a due date: the due date
    # follows the bill's own rule, as on create; a cleared due date is
    # derived the same way. A blank terms text is the default Net 30.
    if (terms_changed or pick is not None or "date" in update_data) and (
        "due_date" not in update_data
    ):
        bill.due_date = document_due_date(db, bill)
    if "due_date" in update_data and bill.due_date is None:
        bill.due_date = document_due_date(db, bill)

    if needs_repost:
        from app.routes.invoices.helpers import _reverse_and_delete_journal
        from app.services.inventory_hooks import reverse_receipts_for_bill

        # the rate each line's use tax was booked at, by line id, before the
        # lines are deleted: the re-post keeps it for a line sent with its id
        booked_use_tax_rates = {ln.id: ln.use_tax_rate for ln in bill.lines}
        booked_accounts = {ln.id: ln.account_id for ln in bill.lines}
        booked_equipment = {ln.id: ln.equipment_id for ln in bill.lines}
        if data.lines is not None:
            sent_ids = set()
            for sent in data.lines:
                if sent.id is not None and sent.id in sent_ids:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Line id {sent.id} is sent twice.",
                    )
                sent_ids.add(sent.id)
                if sent.id is not None and sent.id not in booked_use_tax_rates:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Line id {sent.id} is not a line of this bill. "
                        "The bill was probably changed after you opened it: "
                        "close it and open it again, then make your change. "
                        "(Through the API, add a new line by sending it "
                        "without an id.)",
                    )

        # the links to the customer's invoices come off the old lines and
        # go onto the rebuilt ones below (#1206)
        job_cost_billing.detach_bill_edit(db, billed_cost_plan)
        # each old line leaves a DELETE event with its amounts (#289)
        audited_bulk_delete(db, db.query(BillLine).filter(BillLine.bill_id == bill.id))
        db.flush()
        if txn:
            _reverse_and_delete_journal(db, txn.id)
            txn.date = bill.date
            txn.class_id = bill.class_id
            txn.job_id = bill.job_id

        # retainage_held was validated above, before the teardown.
        bill.retainage_held = retainage_held
        bill.subtotal = subtotal
        bill.tax_rate = tax_rate
        bill.tax_amount = tax_amount
        bill.total = total
        settled(db, bill)

        # What the old lines received into stock comes back out, each
        # receipt at the cost it went in at (#646), before the new lines are
        # received below, so the stock ledger nets to the edit (an invoice
        # edit posts the delta of its sales the same way).
        reverse_receipts_for_bill(
            db,
            bill,
            source_type="bill_edit",
            txn_date=bill.date,
            memo="Edit {receipt}: previous receipt reversed",
        )
        _post_bill_lines(
            db,
            bill,
            vendor,
            effective_lines,
            tax_amount,
            total,
            bill.exchange_rate,
            bill.date,
            existing_transaction=txn,
            retainage_held=retainage_held,
            booked_use_tax_rates=booked_use_tax_rates,
            booked_accounts=booked_accounts,
            booked_equipment=booked_equipment,
        )
        db.flush()
        db.refresh(bill)
        job_cost_billing.carry_bill_edit(db, bill, billed_cost_plan)

        touched_pos = set()
        for link, billed in retally.items():
            poline = db.get(PurchaseOrderLine, link)
            poline.billed_amount = billed
            touched_pos.add(poline.purchase_order_id)
        _resync_po_status(db, touched_pos)

        # Net of retainage is what's payable, so a bill paid down to the held
        # amount is PAID, not stuck PARTIAL (#553).
        if bill.balance_due <= 0 and amount_paid >= _q(total - retainage_held):
            bill.status = BillStatus.PAID
        elif amount_paid > 0:
            bill.status = BillStatus.PARTIAL
        else:
            bill.status = BillStatus.UNPAID
    elif date_changed and txn:
        # A date-only edit moves the posting without replacing its lines.
        txn.date = bill.date

    # a bill moved to another Sub or job may now have a fact standing for
    # it (#1569); one a person just released keeps its release. A hold
    # SlowBooks Pro placed is read again, here and on the Sub's other bills
    # (a paid bill's lien-waiver status may now cover them).
    db.flush()
    program_holds.place(db, [bill])
    program_holds.recheck_for_vendors(db, [bill.vendor_id])
    db.commit()
    db.refresh(bill)
    resp = BillResponse.model_validate(bill)
    DocumentTerms(db, "bill").fill(resp, bill)
    resp.vendor_name = vendor.name
    resp.vendor_compliance = VendorCompliance(**vendor_compliance(vendor))
    resp.warnings = stock_warnings + (
        use_tax_rate_warnings(db, bill) if needs_repost else []
    )
    return _suggest(db, resp, bill)


@router.post("/{bill_id}/void", response_model=BillResponse)
def void_bill(bill_id: int, db: Session = Depends(get_db)):
    bill = db.query(Bill).filter(Bill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")
    _refuse_a_closings_bill(db, bill, "voided")
    stock_warnings = reverse_bill(bill, db)
    db.commit()
    db.refresh(bill)
    resp = BillResponse.model_validate(bill)
    DocumentTerms(db, "bill").fill(resp, bill)
    if bill.vendor:
        resp.vendor_name = bill.vendor.name
        resp.vendor_compliance = VendorCompliance(**vendor_compliance(bill.vendor))
    resp.warnings = stock_warnings
    return resp


def _refuse_a_closings_bill(db: Session, bill: Bill, done: str) -> None:
    """A bill a deal's closing made stands with the closing (#1696): voided
    or changed here alone, the deal's statement would no longer say what
    was posted."""
    from app.services.brokerage_closing import closed_deal_of_bill

    deal = closed_deal_of_bill(db, bill.id)
    if deal is not None and bill.status != BillStatus.VOID:
        raise HTTPException(
            status_code=409,
            detail=said(
                "This bill came from closing the deal {}, so it can't be "
                + done
                + " here. Reopen the deal (Brokerage, Deals), which takes back "
                "everything the closing posted, then correct it and close it "
                "again.",
                deal.property_address,
            ),
        )


def _changes_the_posting(bill: Bill, data: BillUpdate) -> bool:
    """Whether an edit would change what the bill posted: who it is from,
    its date, tax or retainage, or its lines' accounts, jobs and amounts.
    Its number, terms, due date, notes and hold may change."""
    sent = data.model_fields_set
    for key in ("vendor_id", "date", "tax_rate", "retainage_held", "class_id"):
        value = getattr(data, key, None)
        if key in sent and value is not None and value != getattr(bill, key):
            return True
    if data.lines is None:
        return False

    def lines_of(lines):
        return sorted(
            (
                ln.account_id or 0,
                ln.job_id or bill.job_id or 0,
                ln.class_id or 0,
                _q(ln.amount or 0),
            )
            for ln in lines
        )

    return lines_of(data.lines) != lines_of(bill.lines)


def reverse_bill(bill: Bill, db: Session) -> list:
    """Void a bill: its posting reversed and everything it moved put back.
    Returns the stock warnings; the caller commits. What the bill's Void
    does, and what reopening a closed deal does to the closing's bills
    (#1696)."""
    if bill.status == BillStatus.VOID:
        raise HTTPException(status_code=400, detail="Bill already voided")
    # Voiding a bill with payments applied would reverse the full A/P
    # while the bill payment's cash JE + allocations stay on the books —
    # double-counting cash and reversing A/P twice. Require the payment(s)
    # to be voided first so the ledger stays consistent (mirrors void_invoice).
    if (bill.amount_paid or Decimal("0")) > 0:
        raise HTTPException(
            status_code=400,
            detail=(
                "Cannot void a bill with payments applied. Void the "
                "bill payment(s) first, then void the bill."
            ),
        )
    # A cost billed to a customer stays while it is billed (#1206).
    from app.services import job_cost_billing

    billed = job_cost_billing.bill_void_blocker(db, bill)
    if billed is not None:
        raise HTTPException(status_code=409, detail=billed)
    # Voids post a reversing entry dated to the bill — must respect the
    # closing date like invoice/payment/journal voids already do, or a bill
    # can be reversed into a locked period.
    check_closing_date(db, bill.date)

    # The receipts still in stock come back out: past what is on hand, the
    # void says so in the response, or is refused with the setting on, the
    # way a sale past the stock is (W-67), before anything is written.
    from app.routes.invoices.helpers import warn_or_refuse_shorts
    from app.services.inventory_hooks import oversold_by_reversal

    stock_warnings = warn_or_refuse_shorts(db, oversold_by_reversal(db, bill), "void")

    # A bill the QuickBooks Online import carried onto 2000 with no posting:
    # its balance moves off 2000 to QuickBooks' payable, so the A/P aging
    # still equals 2000 (#713, as #704 does for a carried invoice)
    from app.services.qbo_export_import import void_carried_payable_posting

    void_carried_payable_posting(db, bill=bill)

    reversal_id = None
    if bill.transaction_id:
        from app.models.transactions import TransactionLine

        original_lines = (
            db.query(TransactionLine)
            .filter(TransactionLine.transaction_id == bill.transaction_id)
            .all()
        )
        reverse_lines = reversing_lines(original_lines)
        if reverse_lines:
            reversal_id = create_journal_entry(
                db,
                bill.date,
                f"VOID Bill {bill.bill_number}",
                reverse_lines,
                source_type="bill_void",
                source_id=bill.id,
                class_id=bill.class_id,
                job_id=bill.job_id,
            ).id

    # Phase 11: the receipts come back out at the cost they went in at, one
    # reversal per receipt naming it and linked to the reversing entry, which
    # already undoes the Inventory side (#646; what the pool cannot absorb is
    # posted by the hook, #647).
    from app.services.inventory_hooks import reverse_receipts_for_bill

    reverse_receipts_for_bill(
        db,
        bill,
        source_type="bill_void",
        txn_date=bill.date,
        memo="VOID {receipt}",
        transaction_id=reversal_id,
    )

    # Give the billed dollars back to the commitment this bill drew on, and
    # reopen it (#553): the reversing JE above already backed out the A/P and
    # any Retainage Payable (2050) credits.
    touched_pos = set()
    for line in bill.lines:
        if not line.purchase_order_line_id:
            continue
        poline = db.get(PurchaseOrderLine, line.purchase_order_line_id)
        if not poline:
            continue
        poline.billed_amount = _q(
            max(
                Decimal("0"),
                Decimal(str(poline.billed_amount or 0))
                - Decimal(str(line.amount or 0)),
            )
        )
        touched_pos.add(poline.purchase_order_id)
    _resync_po_status(db, touched_pos)

    # A retainage-release bill (#555) gave the figure back to its commitment;
    # voiding it (the reversing JE above already backed out the 2050/A-P split)
    # restores the outstanding retainage on the commitment.
    if (bill.retainage_released or Decimal("0")) > 0 and bill.po_id:
        po = db.get(PurchaseOrder, bill.po_id)
        if po is not None:
            po.retainage_released = _q(
                max(
                    Decimal("0"),
                    Decimal(str(po.retainage_released or 0))
                    - Decimal(str(bill.retainage_released or 0)),
                )
            )

    bill.status = BillStatus.VOID
    # a void bill is paid by no one: its payment hold ends with it (#1555)
    bill.on_hold = False
    bill.hold_reason = None
    bill.hold_placed_by = None
    bill.hold_facts = None
    settled(db, bill)
    return stock_warnings


def _refuse_hold_on(bill: Bill) -> None:
    """A hold is on a bill that is still to be paid: never a void or a paid
    one (#1555)."""
    if bill.status == BillStatus.VOID:
        raise HTTPException(status_code=400, detail="A void bill can't be put on hold.")
    if bill.status == BillStatus.PAID:
        raise HTTPException(status_code=400, detail="A paid bill can't be put on hold.")


PROGRAM_HOLD_TOKEN_REFUSAL = (
    "SlowBooks Pro placed this hold from the paperwork on file. A person "
    "signed in to SlowBooks Pro releases it; an API token or the AI "
    "assistant can't."
)


def _refuse_token_on_program_hold(request: Optional[Request], bill: Bill) -> None:
    """A hold SlowBooks Pro placed (#1569) is released by a person signed
    in, never by an API token (the AI assistant connects with one): no
    token permission names releasing such a hold, so none is assumed."""
    if not program_holds.placed_by_program(bill):
        return
    state = getattr(request, "state", None) if request is not None else None
    if getattr(state, "token_principal", None):
        raise HTTPException(status_code=403, detail=PROGRAM_HOLD_TOKEN_REFUSAL)


def _acting(db: Session) -> str:
    from app.services.request_context import acting_username

    return db.info.get("acting_username") or acting_username.get() or "system"


def _release_by_person(request: Optional[Request], db: Session, bill: Bill) -> None:
    """A person releases a bill's hold (#1569): a hold SlowBooks Pro placed
    is refused to an API token; the paperwork facts that stand for the bill
    now are recorded as released, so SlowBooks Pro neither holds the bill
    again nor suggests it for one of them. The bill's own hold fields are
    the caller's to clear."""
    _refuse_token_on_program_hold(request, bill)
    program_holds.record_release(db, bill, _acting(db))
    bill.hold_placed_by = None
    bill.hold_facts = None


@router.post("/{bill_id}/hold", response_model=BillResponse)
def place_bill_hold(
    bill_id: int,
    data: Optional[BillHoldRequest] = None,
    db: Session = Depends(get_db),
):
    """Put a bill on payment hold, with an optional reason: it can't be
    paid, or settled by a discount or a vendor credit, until the hold is
    released. Moves no money, so a bill in a closed period may be held."""
    bill = db.query(Bill).filter(Bill.id == bill_id).with_for_update().first()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")
    _refuse_hold_on(bill)
    bill.on_hold = True
    bill.hold_reason = clean_reason(data.reason if data else None)
    # a hold put on by a person is theirs, even over one the program placed
    bill.hold_placed_by = None
    bill.hold_facts = None
    db.commit()
    db.refresh(bill)
    return get_bill(bill.id, db)


@router.post("/{bill_id}/release-hold", response_model=BillResponse)
def release_bill_hold(
    bill_id: int, db: Session = Depends(get_db), request: Request = None
):
    """Release a bill's payment hold so it can be paid. A bill not on hold
    (a paid or void one among them) is answered as it is, nothing written.
    A hold SlowBooks Pro placed from the paperwork (#1569) is released by a
    person signed in, not an API token, and the release sticks: the facts
    behind it do not hold the bill again."""
    bill = db.query(Bill).filter(Bill.id == bill_id).with_for_update().first()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")
    if bill.on_hold or bill.hold_reason is not None:
        if bill.on_hold:
            _release_by_person(request, db, bill)
        bill.on_hold = False
        bill.hold_reason = None
        bill.hold_placed_by = None
        bill.hold_facts = None
        db.commit()
        db.refresh(bill)
    return get_bill(bill.id, db)


@router.post("/apply-program-holds")
def apply_program_holds(db: Session = Depends(get_db)):
    """Hold every open Sub's bill a paperwork fact stands for, when the
    company lets SlowBooks Pro hold bills (#1569); Pay Bills asks first, as
    a certificate of insurance expires by the date alone. Off, nothing is
    written. Answers the bills held now."""
    held = program_holds.place_everywhere(db)
    # a hold SlowBooks Pro placed whose paperwork is now on file was lifted
    # too, with the setting on or off
    db.commit()
    return {
        "enabled": program_holds.enabled(db),
        "placed": len(held),
        "bills": [
            {"id": b.id, "bill_number": b.bill_number, "hold_reason": b.hold_reason}
            for b in held
        ],
    }
