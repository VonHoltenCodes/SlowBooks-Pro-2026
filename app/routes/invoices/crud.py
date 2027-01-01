import uuid
from datetime import date as date_type
from decimal import Decimal
from types import SimpleNamespace
from typing import Optional

from fastapi import Depends, HTTPException, Request, Response
from app.services.record_version import SaveGuard
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy.exc import IntegrityError

from app.services import request_keys, whole_quantities
from app.services.settings_service import default_sales_tax_rate
from app.database import get_db
from app.routes._helpers import (
    clamp_pagination,
    empty_tax_rate_is_zero,
    reject_null_updates,
)
from app.models.invoices import INVOICE_OPEN, Invoice, InvoiceLine, InvoiceStatus
from app.models.contacts import Customer
from app.services.sub_customers import INVOICE_ADDRESS_FIELDS, invoice_addresses
from app.services.tax_exemption import (
    note_certificate,
    refresh_certificate_copy,
    settle_tax_exempt,
)
from app.schemas.invoices import InvoiceCreate, InvoiceUpdate, InvoiceResponse
from app.services.accounting import (
    _q,
)
from app.services.invoice_po_links import linked_purchase_orders
from app.services.numbering import next_invoice_number
from app.services.pay_applications import (
    invoice_is_release_only,
    invoice_retainage_lines,
    pay_application_number,
)
from app.services.payment_terms import (
    DocumentTerms,
    document_due_date,
    picked_term_id,
    retie,
)
from app.services.closing_date import check_closing_date
from app.services import cost_categories, job_cost_billing, pending_attachments

from app.routes.invoices._router import router
from app.services.contact_balances import home_amount
from app.services import attention
from app.routes.invoices.helpers import (
    invoice_customer_name,
    confirm_credit_limit,
    confirm_zero_total,
    enter_in_books,
    fill_last_emailed,
    opening_status,
    refuse_due_before_date,
    resolve_line_taxable,
    _due_date_from_terms,
    _compute_totals,
    _post_invoice_journal,
    kept_tax,
    money_applied,
    refuse_moving_money,
    refuse_negative_lines,
    refuse_negative_sale,
    _reverse_and_delete_journal,
    warn_or_refuse_oversell,
)
from app.services.donor_documents import document_label, invoice_name
from app.services.draft_invoices import is_draft, refuse_status_change
from app.services.jobs_service import (
    refuse_other_customers_jobs,
    refuse_other_customers_jobs_on_edit,
)
from app.services.job_costing import refuse_unknown_line_costs
from app.services.terminology import document_reference, said, terms_from_db
from app.services.audit import _actor, audited_bulk_delete
from app.services.stored_figures import settled


@router.get("", response_model=list[InvoiceResponse])
def list_invoices(
    status: str = None,
    customer_id: int = None,
    is_sales_receipt: bool = None,
    open_only: bool = False,
    billed_to: bool = False,
    search: str = None,
    # plain defaults, not Query(): the Sales Receipts list calls this as a
    # function
    start_date: Optional[date_type] = None,
    end_date: Optional[date_type] = None,
    skip: int = 0,
    limit: int = 500,
    db: Session = Depends(get_db),
):
    """Newest first, a page at a time (500 by default, at most 1,000).
    start_date, end_date: the invoices dated in the range, both ends
    included; one end alone is open on the other side, as the journal's
    list reads them (#1909).
    search: the invoices whose number or customer's name holds the words,
    so a picker can reach one older than its newest page (#1848).
    open_only: the invoices money can still be applied to (open, sent or
    partial, with a balance due) — what Receive Payment, Batch Payments
    and the credit screens offer. Filtered here, so an old open invoice is
    never lost behind the newest page of paid ones (issue #191).
    billed_to, with customer_id: the invoices billed to that customer, its
    own and those of sub-customers billed with it (#638), what Receive
    Payment offers a property."""
    skip, limit = clamp_pagination(skip, limit)
    # Eager-load customer (used for customer_name) and lines (in the
    # response model). Without these, returning 500 invoices triggered
    # 1001 extra queries — one per .customer access and one per .lines
    # access during model_validate.
    q = db.query(Invoice).options(
        joinedload(Invoice.customer),
        joinedload(Invoice.contact),
        selectinload(Invoice.lines),
    )
    if status:
        q = q.filter(Invoice.status == status)
    if open_only:
        q = q.filter(
            Invoice.status.in_(INVOICE_OPEN),
            Invoice.balance_due > 0,
        )
    if customer_id and billed_to:
        from app.services.sub_customers import billed_subs

        q = q.filter(
            Invoice.customer_id.in_(
                [customer_id] + [s.id for s in billed_subs(db, customer_id)]
            )
        )
    elif customer_id:
        q = q.filter(Invoice.customer_id == customer_id)
    if is_sales_receipt is not None:
        q = q.filter(Invoice.is_sales_receipt == is_sales_receipt)
    if start_date is not None:
        q = q.filter(Invoice.date >= start_date)
    if end_date is not None:
        q = q.filter(Invoice.date <= end_date)
    if search and search.strip():
        like = f"%{search.strip()}%"
        q = q.filter(
            or_(
                Invoice.invoice_number.ilike(like),
                Invoice.customer.has(Customer.name.ilike(like)),
            )
        )
    invoices = (
        q.order_by(Invoice.date.desc(), Invoice.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    results = []
    # the discounts taken, one query for the page (not one a row)
    terms_reader = DocumentTerms(db, "invoice").prefetch(invoices)
    for inv in invoices:
        resp = InvoiceResponse.model_validate(inv)
        terms_reader.fill(resp, inv)
        if inv.customer:
            # "Parent: Sub" for a sub-customer's, as the pickers say it
            resp.customer_name = invoice_customer_name(inv)
        resp.contact_name = attention.printed_name(inv)
        results.append(resp)
    fill_last_emailed(db, results)
    return results


@router.get("/{invoice_id}", response_model=InvoiceResponse)
def get_invoice(invoice_id: int, db: Session = Depends(get_db)):
    inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    resp = InvoiceResponse.model_validate(inv)
    DocumentTerms(db, "invoice").fill(resp, inv)
    if inv.customer:
        resp.customer_name = invoice_customer_name(inv)
    resp.contact_name = attention.printed_name(inv)
    resp.pay_application_number = pay_application_number(db, inv)
    resp.release_only = invoice_is_release_only(inv)
    resp.retainage_lines = invoice_retainage_lines(inv, resp.pay_application_number)
    resp.linked_purchase_orders = linked_purchase_orders(db, inv.id)
    resp.applied_money = money_applied(db, inv, history=True)
    # The View names each line's item as the invoice holds it, an item made
    # inactive since included (NEW-318)
    items = {line.id: line.item for line in inv.lines}
    for line in resp.lines:
        item = items.get(line.id)
        if item is not None:
            line.item_name = item.name
            line.item_code = item.code
    fill_last_emailed(db, [resp])
    return resp


def _check_fair_value(fair_value_amount, total) -> None:
    """A donation receipt's fair-value-of-goods can't exceed the gift."""
    if fair_value_amount is None:
        return
    fv = Decimal(str(fair_value_amount))
    if fv < 0 or fv > Decimal(str(total)):
        raise HTTPException(
            status_code=400,
            detail="Fair value of goods or services must be between 0 and the total",
        )


@router.post("", response_model=InvoiceResponse, status_code=201)
def create_invoice(
    data: InvoiceCreate,
    db: Session = Depends(get_db),
    request: Request = None,
    response: Response = None,
):
    """Make an invoice. An `Idempotency-Key` header makes the request safe to
    send again, as it does a payment: the same key with the same body answers
    with the first invoice (`X-Replayed: true`) and makes nothing more, and
    the same key with another body is refused."""
    # A program that works offline sends what it queued again after a dropped
    # connection (#1985): the key names the intended invoice, reserved before
    # anything is written and answered from then on. A caller inside the
    # program (a sales receipt, a billed ticket) passes no request.
    replay = request_keys.reserve(
        db,
        request,
        "POST /api/invoices",
        data.model_dump(),
        _actor(db),
        what="invoice",
    )
    if replay is not None and not isinstance(replay, request_keys.Reservation):
        return replay
    return post_invoice(data, db, keyed=replay, response=response)


def post_invoice(
    data: InvoiceCreate,
    db: Session,
    *,
    number: str | None = None,
    keyed=None,
    response: Response | None = None,
):
    """The one path an invoice is made by: the New Invoice form, the API,
    sales receipts, billed tickets and the CSV invoice import (#882), which
    gives `number`, the number the invoice already had in the program it
    came from. Without it the next number in the company's series is
    assigned.

    With ``status: "draft"`` the invoice is saved and not posted: it takes
    its number and nothing else happens in the books. What only matters to
    the books (the closing date, the $0.00 question, the credit limit, the
    stock on hand) is asked when it is posted (post_draft_invoice)."""
    words = terms_from_db(db)
    draft = data.status == InvoiceStatus.DRAFT
    if not draft:
        check_closing_date(db, data.date)
    # files attached on the form before this save (#881): checked before
    # anything is written, attached with the invoice below
    pending = pending_attachments.take(db, data.pending_attachments)
    customer = db.query(Customer).filter(Customer.id == data.customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    # the Attn contact (#1231): one of the customer's active contacts, saved
    # with its name
    contact = attention.for_new(db, customer, data.contact_id)
    noun = document_label(SimpleNamespace(is_pledge=data.is_pledge), words).lower()
    # The job, on the header or a line, is this customer's (NEW-36).
    refuse_other_customers_jobs(db, customer.id, data.job_id, data.lines, noun, words)
    # Bill job costs (#1206): each cost a line bills is this customer's and
    # has that much left, checked (and the line put on the cost's job)
    # before anything is written.
    from app.services.currency import home_currency

    job_cost_billing.check_links(
        db,
        customer_id=customer.id,
        lines=data.lines,
        currency_is_home=(data.currency or home_currency(db)).upper()
        == home_currency(db),
    )
    # the cost category of each line (#1206), and where it posts by it
    in_category = cost_categories.settle_lines(db, data.lines)

    # An explicit pick of a list entry (#664): validated here, so a bad one
    # is refused before anything is written.
    term_id = picked_term_id(db, data.terms, data.payment_term_id)
    # Parse terms for due date (explicit due_date wins; else derive from terms)
    due_date = data.due_date or _due_date_from_terms(db, data.date, data.terms)
    refuse_due_before_date(data.date, due_date)
    refuse_negative_lines(db, data.lines)
    whole_quantities.refuse_fractional_lines(db, data.lines)
    refuse_unknown_line_costs(db, data.lines)
    # the Tax exempt switch: as sent, else the job's, else the customer's
    # (#864); on, no line is taxed
    exempt = settle_tax_exempt(db, data.tax_exempt, customer, data.job_id)
    resolve_line_taxable(db, data.lines, customer, exempt)
    # No rate sent: the company's Default Tax Rate, as the form starts one
    # (#1129); a rate sent, 0 included, is kept.
    if data.tax_rate is None:
        data.tax_rate = default_sales_tax_rate(db)
    subtotal, tax_amount, total = _compute_totals(data.lines, data.tax_rate)
    # discounts past the lines, or a taxable one past the taxed lines: said
    # in a sentence before the $0.00 question, never a 500 at the posting
    refuse_negative_sale(data.lines, data.tax_rate, total, noun)
    if not draft:
        confirm_zero_total(total, data.allow_zero_total, noun)
    _check_fair_value(data.fair_value_amount, total)

    # Capture every customer field we need post-flush, because we may have to
    # rollback the session (which expires `customer`) when two concurrent
    # requests both compute MAX+1 and race for the same invoice number.
    cust_id = customer.id
    cust_name = customer.full_name
    # The Bill To whole is the payer's (#638; the parent of a sub-customer
    # billed with it), its street with its name and country, and the
    # ship-to the customer's, its country with it; an address part the
    # request gives a value wins. One left out, or sent empty, is the
    # customer's, as it always was on create (an edit's "" blanks a part).
    given = {k: getattr(data, k) for k in INVOICE_ADDRESS_FIELDS}
    cust_fields = invoice_addresses(db, customer, {k: v for k, v in given.items() if v})

    invoice = None
    invoice_number = None
    last_err = None
    # Retry the number assignment a few times — next_invoice_number is just
    # MAX+1 (no row-level lock), so two concurrent creates can both compute
    # the same number and one will hit the invoices.invoice_number UNIQUE
    # constraint at flush. The constraint is the safety net; this is the UX.
    from app.services.currency import resolve_rate

    doc_currency, doc_rate = resolve_rate(db, data.currency, data.exchange_rate)
    # Past the customer's credit limit? Ask, on the API as in the form
    # (#256). A sales receipt, paid as it is made, comes through here with
    # the flag set by its own route: it owes nothing.
    stock_warnings: list[str] = []
    if not draft:
        confirm_credit_limit(
            db,
            customer,
            home_amount(total, doc_rate),
            data.allow_over_credit_limit,
            noun,
        )
        # More of a stock item than is on hand (#642): said in the response,
        # or refused here when Settings says so. Nothing is written yet.
        stock_warnings = warn_or_refuse_oversell(db, data.lines)

    for _ in range(1 if number else 10):
        invoice_number = number or next_invoice_number(db)
        invoice = Invoice(
            invoice_number=invoice_number,
            currency=doc_currency,
            exchange_rate=doc_rate,
            customer_id=cust_id,
            status=InvoiceStatus.DRAFT if draft else opening_status(total),
            date=data.date,
            due_date=due_date,
            terms=data.terms,
            payment_term_id=term_id,
            po_number=data.po_number,
            contact_id=contact["contact_id"],
            contact_name=contact["contact_name"],
            subtotal=subtotal,
            tax_rate=data.tax_rate,
            tax_amount=tax_amount,
            total=total,
            notes=data.notes,
            class_id=data.class_id,
            job_id=data.job_id,
            tax_exempt=exempt,
            is_pledge=data.is_pledge,
            no_online_payment=data.no_online_payment,
            fair_value_amount=data.fair_value_amount,
            fair_value_description=data.fair_value_description,
            **cust_fields,
        )
        face = document_label(invoice, words)
        db.add(invoice)
        try:
            db.flush()
            break
        except IntegrityError as e:
            if "invoice_number" not in str(e.orig).lower():
                raise
            if number:
                # a number given is that invoice's own; another one is
                # never put in its place
                db.rollback()
                raise HTTPException(
                    status_code=409,
                    detail=f"{document_reference(face, number)} is already in "
                    "the books.",
                ) from e
            last_err = e
            db.rollback()
            invoice = None
    if invoice is None:
        raise HTTPException(
            status_code=503,
            detail="Could not assign a unique invoice number after several "
            "retries; please retry the request.",
        ) from last_err

    line_rows = []
    for i, line_data in enumerate(data.lines):
        line = InvoiceLine(
            invoice_id=invoice.id,
            item_id=line_data.item_id,
            description=line_data.description,
            quantity=line_data.quantity,
            rate=line_data.rate,
            amount=_q(Decimal(str(line_data.quantity)) * Decimal(str(line_data.rate))),
            class_name=line_data.class_name,
            job_id=line_data.job_id,
            class_id=line_data.class_id,
            cost_code_id=line_data.cost_code_id,
            cost_type=line_data.cost_type,
            is_taxable=(
                line_data.is_taxable if line_data.is_taxable is not None else True
            ),
            line_order=i,
            **in_category[i],
        )
        db.add(line)
        line_rows.append(line)
    if any(ln.billed_costs for ln in data.lines):
        db.flush()
        job_cost_billing.write_links(db, invoice, data.lines, line_rows)

    if not draft:
        # rows in a cost category carry the accounts their categories post to
        journal_lines = None
        if any(in_category):
            db.flush()
            journal_lines = line_rows
        enter_in_books(db, invoice, data.lines, cust_name, journal_lines=journal_lines)
    db.flush()
    pending_attachments.bind(db, pending, "invoice", invoice.id)

    # the answer is built before the commit, so a request key keeps it in
    # the same transaction as the invoice (#1985)
    db.flush()
    db.refresh(invoice)
    resp = InvoiceResponse.model_validate(invoice)
    DocumentTerms(db, "invoice").fill(resp, invoice)
    resp.customer_name = cust_name
    resp.contact_name = contact["contact_name"]
    resp.warnings = stock_warnings
    note_certificate(
        db, resp, customer, invoice.date, invoice.job_id, bool(invoice.tax_exempt)
    )
    request_keys.finish(db, keyed, 201, resp.model_dump(mode="json"), response)
    db.commit()
    return resp


@router.put("/{invoice_id}", response_model=InvoiceResponse)
def update_invoice(
    invoice_id: int,
    data: InvoiceUpdate,
    db: Session = Depends(get_db),
    guard: SaveGuard = Depends(),
):
    """Edit an invoice: what the request sends changes, what it leaves out
    stays as stored.

    The addresses (2.31.1): a bill or ship address part sent, or
    ``ship_to_country``, is what the invoice gets, "" or null blanking it.
    The Bill To's name and country stay the ones the invoice was billed
    with. An edit that moves the invoice to another customer takes the
    new customer's addresses as create does, the payer's whole Bill To
    (street, name and country) and the customer's own Ship To with its
    country, and a part sent with the move wins over the one copied, ""
    or null blanking it. The invoice form sends no address part: its save
    keeps the stored addresses, and a change of customer there takes the
    new customer's. A move is refused (409 ``money_applied``) while a
    payment or credit memo is applied to the invoice, naming each; an
    unpaid invoice moves."""
    invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if invoice.status == InvoiceStatus.VOID:
        # the document by its own name (a program-fee invoice is no pledge)
        raise HTTPException(
            status_code=400,
            detail=said(
                "Cannot edit voided {}",
                invoice_name(invoice, terms_from_db(db)).lower(),
            ),
        )
    guard.check(db, invoice)
    # Stripe holds the same figures of an invoice it sent (#1692), so nothing
    # on it changes here.
    from app.services.stripe_invoicing import refuse_if_held

    refuse_if_held(db, invoice, "changed")
    words = terms_from_db(db)
    # A draft is not in the books, so an edit of it posts nothing and none
    # of what guards the books is asked until it is posted.
    draft = is_draft(invoice)
    if not draft:
        check_closing_date(db, invoice.date)
    # A pay application's invoice carries the retainage leg (1150); an edit here
    # would repost it without that leg, so only the notes change (#576), and
    # the No online payment switch (#1295), which posts nothing.
    if invoice.pay_application_id is not None:
        other = set(data.model_fields_set) - {"notes", "no_online_payment"}
        if other:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This invoice comes from a payment application; change the "
                    "application instead. Only the notes and No online payment "
                    "can be edited here."
                ),
            )
    # A billing schedule milestone's invoice keeps its lines, customer and
    # job (#1090), so the schedule's invoiced and left to bill stay true.
    from app.services.billing_schedules import refuse_invoice_edit

    refuse_invoice_edit(db, invoice, data)
    # Turning No online payment on ends the pay token; a checkout opened
    # from it that could still take the money holds the switch back (#1295).
    if data.no_online_payment and not invoice.no_online_payment:
        from app.services.payments import refuse_open_checkout

        refuse_open_checkout(db, invoice)

    # An open invoice carried over from QuickBooks Online onto 1100 has no
    # posting of its own: its balance is the history's. An edit of its lines
    # would post a debit and a credit both on 1100 and move the aging without
    # moving the control (#704), so the lines stay as they came; the dates,
    # terms and notes edit as on any invoice.
    if data.lines is not None:
        from app.services.qbo_export_import import is_carried_invoice

        if is_carried_invoice(db, invoice):
            # the form sends every line as stored: the same lines are no
            # change, and are left out so nothing is posted for them; a
            # line's words count as much as its figures (W-118: a changed
            # description answered 200 and was dropped)
            def as_sent(ln):
                return (
                    ln.item_id,
                    _q(Decimal(str(ln.quantity)) * Decimal(str(ln.rate))),
                    ln.description or "",
                )

            sent = [as_sent(ln) for ln in data.lines]
            stored = [as_sent(ln) for ln in invoice.lines]
            if sent != stored:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "This invoice was carried over from QuickBooks Online as an "
                        "open balance, so its lines and amount stay as they came. "
                        "Void it and enter the invoice again, or post a credit memo "
                        "for the difference."
                    ),
                )
            data = data.model_copy(update={"lines": None})

    update_data = reject_null_updates(
        Invoice,
        empty_tax_rate_is_zero(
            data.model_dump(
                exclude_unset=True,
                exclude={"lines", "allow_zero_total", "release_billed_costs"},
            )
        ),
    )
    # The Attn contact (#1231), checked before anything changes: one of the
    # customer's active contacts; the one already picked keeps the name saved
    # with it, and a move to another customer clears it, the contact being
    # the old customer's.
    customer_after = db.get(
        Customer, update_data.get("customer_id") or invoice.customer_id
    )
    if customer_after is not None:
        attention.check_edit(db, invoice, customer_after, update_data)
    # Bill job costs (#1206): lines resent with no word of the costs the
    # invoice bills would let them all go; said, not done.
    job_cost_billing.refuse_silent_release(
        db, invoice, data.lines, data.release_billed_costs
    )
    # a discount taken under its terms and date keeps them (#664)
    from app.services.early_pay_discounts import refuse_moving_its_terms

    refuse_moving_its_terms(db, invoice, update_data, "invoice")
    if update_data.get("customer_id") not in (None, invoice.customer_id):
        moved_to = db.get(Customer, update_data["customer_id"])
        if moved_to is None:
            raise HTTPException(status_code=404, detail="Customer not found")
        # The money on an invoice stays with its customer (round 3). Read
        # under the row lock a payment takes: a payment landing now is
        # either seen here or waits for the move.
        invoice = (
            db.query(Invoice)
            .filter(Invoice.id == invoice_id)
            .with_for_update()
            .populate_existing()
            .first()
        )
        refuse_moving_money(db, invoice, moved_to, words)
    # What the edit changes — the customer, the header's job, a line's job —
    # must leave the invoice on its customer's jobs (NEW-36); what it leaves
    # alone is not judged, so a note saved over a job the user didn't touch
    # (books from before the rule) goes through, from the form too, which
    # sends every field as stored.
    refuse_other_customers_jobs_on_edit(
        db,
        invoice,
        update_data,
        data.lines,
        document_label(invoice, words).lower(),
        words,
    )
    # Checked against the dates the invoice will have after this edit; a
    # cleared due date is derived from the terms below, so it cannot be early.
    refuse_due_before_date(
        update_data.get("date") or invoice.date,
        update_data.get("due_date", invoice.due_date),
    )
    # Bill job costs (#1206): the costs the edit's lines bill, checked
    # against the customer and currency the invoice has after it; what this
    # invoice bills now is its own to keep or change.
    from app.services.currency import home_currency

    currency_after = (
        update_data.get("currency") or invoice.currency or home_currency(db)
    ).upper()
    if data.lines is not None:
        job_cost_billing.check_links(
            db,
            customer_id=update_data.get("customer_id") or invoice.customer_id,
            lines=data.lines,
            currency_is_home=currency_after == home_currency(db),
            invoice_id=invoice.id,
        )
        in_category = cost_categories.settle_lines(db, data.lines, invoice)
    elif job_cost_billing.invoice_bills_costs(db, invoice.id):
        if currency_after != home_currency(db):
            raise HTTPException(
                status_code=400,
                detail="This invoice bills job costs, which are billed in "
                "the company's own currency. Take the job costs off the "
                "invoice before changing its currency.",
            )
        if update_data.get("customer_id") not in (None, invoice.customer_id):
            raise HTTPException(
                status_code=400,
                detail="This invoice bills job costs of this customer's "
                "jobs. Take the job costs off the invoice before moving it "
                "to another customer.",
            )
    status_requested = "status" in update_data
    requested_status = update_data.pop("status", None)
    if status_requested and requested_status == InvoiceStatus.VOID:
        raise HTTPException(
            status_code=400,
            # the route is said as it is: the boundary's vocabulary swap
            # must not turn it into /api/pledges/N/void, which is no route
            detail=said(
                "An invoice is voided with its void action, not by editing its "
                "status: use POST {}",
                f"/api/invoices/{invoice_id}/void",
            ),
        )
    if status_requested and requested_status is None:
        raise HTTPException(
            status_code=400,
            detail="status cannot be empty; leave it out to keep the invoice's status",
        )
    if status_requested:
        refuse_status_change(db, invoice, requested_status)
    date_changed = data.date is not None and data.date != invoice.date
    stock_warnings: list[str] = []

    if "currency" in update_data or "exchange_rate" in update_data:
        from app.services.currency import resolve_rate

        currency = update_data.get("currency", invoice.currency)
        # A new currency cannot inherit the previous currency's rate. Reuse
        # CREATE's resolution, including rate 1 for the home currency.
        rate = update_data.get(
            "exchange_rate",
            invoice.exchange_rate if currency == invoice.currency else None,
        )
        update_data["currency"], update_data["exchange_rate"] = resolve_rate(
            db, currency, rate
        )

    # The switch the edit leaves (#864): as sent, else as it was; on for a
    # non-taxable customer, the one the invoice has after the edit.
    exempt_after = settle_tax_exempt(
        db,
        update_data.get("tax_exempt"),
        db.get(Customer, update_data.get("customer_id", invoice.customer_id)),
        update_data.get("job_id", invoice.job_id),
        current=invoice.tax_exempt,
    )
    update_data["tax_exempt"] = exempt_after
    repost_fields = {
        "tax_rate",
        "currency",
        "exchange_rate",
        "class_id",
        "job_id",
        "customer_id",
        "tax_exempt",
    }
    needs_recompute = data.lines is not None or any(
        key in update_data and update_data[key] != getattr(invoice, key)
        for key in repost_fields
    )
    if needs_recompute:
        # Validate the proposed total before changing headers, lines or journals.
        if data.lines is not None:
            refuse_negative_lines(db, data.lines, invoice)
            # a line sent back as it was saved stands (#1885)
            whole_quantities.refuse_fractional_lines(db, data.lines, invoice.lines)
            refuse_unknown_line_costs(db, data.lines)
            customer = db.get(
                Customer, update_data.get("customer_id", invoice.customer_id)
            )
            resolve_line_taxable(db, data.lines, customer, exempt_after)
            effective_lines = data.lines
        else:
            effective_lines = list(invoice.lines)
            new_customer_id = update_data.get("customer_id")
            if new_customer_id not in (None, invoice.customer_id):
                # A new customer without resending the lines: a non-taxable
                # customer's exemption covers the stored lines too, as it
                # does on create (found integrating the 2.17.3 fixes).
                resolve_line_taxable(
                    db,
                    effective_lines,
                    db.get(Customer, new_customer_id),
                    exempt_after,
                )
            elif exempt_after and not invoice.tax_exempt:
                # switched on without resending the lines (#864)
                resolve_line_taxable(db, effective_lines, None, True)
        # the rate the edit leaves: a null sent is 0 (empty_tax_rate_is_zero),
        # worked out as an explicit 0 is, not at the rate stored before
        tax_rate = update_data.get("tax_rate", invoice.tax_rate)
        subtotal, tax_amount, total = _compute_totals(effective_lines, tax_rate)
        kept = kept_tax(invoice, tax_rate, effective_lines)
        if kept is not None:
            tax_amount, total = kept, _q(subtotal + kept)
        # before the $0.00 question and the amount-paid check, so an edit
        # to a negative total is told what is wrong (an unpaid invoice was
        # told it was "less than the amount already paid")
        refuse_negative_sale(
            effective_lines,
            tax_rate if kept is None else 0,
            total,
            document_label(invoice, words).lower(),
        )
        if not draft:
            confirm_zero_total(
                total, data.allow_zero_total, document_label(invoice, words).lower()
            )
        if total < invoice.amount_paid:
            from app.services.early_pay_discounts import discounted_on

            part = discounted_on(db, invoice, "invoice")
            raise HTTPException(
                status_code=400,
                detail=said(
                    "{} total cannot be less than the amount already paid",
                    invoice_name(invoice, words),
                )
                + (f" (${invoice.amount_paid:,.2f}{part})" if part else ""),
            )
        # An edit that raises what this invoice leaves owing, or moves it to
        # another customer, asks about the credit limit as a new invoice
        # does (#256); one that lowers it never does, even over the limit.
        new_rate = update_data.get("exchange_rate", invoice.exchange_rate)
        new_owed = home_amount(_q(total - invoice.amount_paid), new_rate)
        now_owed = home_amount(invoice.balance_due, invoice.exchange_rate)
        new_customer_id = update_data.get("customer_id", invoice.customer_id)
        if not draft and (
            new_owed > now_owed or new_customer_id != invoice.customer_id
        ):
            confirm_credit_limit(
                db,
                db.get(Customer, new_customer_id),
                new_owed,
                data.allow_over_credit_limit,
                document_label(invoice, words).lower(),
                exclude_invoice_id=(
                    invoice.id if new_customer_id == invoice.customer_id else None
                ),
            )
        # New lines that take a stock item past what is on hand (#642):
        # only what the edit adds counts, since the stored lines already
        # came out of stock. Said in the response, or refused when Settings
        # says so; still before anything is written.
        if data.lines is not None and not draft:
            stock_warnings = warn_or_refuse_oversell(
                db, data.lines, before=list(invoice.lines)
            )

    # An invoice or sales receipt the QuickBooks Online import created
    # becomes ours when its amounts or date change: the import's posting for
    # it is reversed here, and it gets a posting of its own below, so A/R is
    # never counted twice. An edit of its words alone leaves it as it is.
    from app.services import qbo_documents

    adopting = (
        not draft
        and (needs_recompute or date_changed)
        and qbo_documents.adopt_invoice(db, invoice)
    )

    if not draft and (needs_recompute or date_changed):
        from sqlalchemy import and_, or_
        from app.models.transactions import Transaction
        from app.services.bank_posting import assert_not_reconciled

        postings = (
            db.query(Transaction)
            .filter(
                or_(
                    Transaction.id == invoice.transaction_id,
                    and_(
                        Transaction.source_type.in_(("invoice", "invoice_edit")),
                        Transaction.source_id == invoice.id,
                    ),
                )
            )
            .all()
        )
        # Check every affected posting before mutating any invoice/journal state.
        for posting in postings:
            assert_not_reconciled(posting)
        if date_changed:
            check_closing_date(db, data.date)
            for posting in postings:
                check_closing_date(db, posting.date)
            for posting in postings:
                posting.date = data.date

    previous_customer_id = invoice.customer_id
    previous_job_id = invoice.job_id
    terms_before = invoice.terms
    # An explicit pick of a list entry is set through picked_term_id below,
    # not straight onto the column, so a bad one is refused (#664).
    pick = update_data.pop("payment_term_id", None)
    kept_off_online = invoice.no_online_payment
    for key, val in update_data.items():
        if key == "is_pledge" and val is None:
            continue
        setattr(invoice, key, val)
    # Kept off online payment (#1295): the pay token goes with the save
    # (models.invoices._no_pay_token), so a link already sent stops
    # working. Put back on, the invoice gets a new link, as a new invoice
    # does; the old one is not brought back.
    if kept_off_online and not invoice.no_online_payment:
        invoice.payment_token = str(uuid.uuid4())
    # Terms the person changed tie the invoice to the entry they name now
    # (#664); the same terms sent back (the form always sends them) leave
    # it as it was saved, tied or not.
    terms_changed = retie(db, invoice, terms_before)
    # An explicit pick ties it even when its text is the entry's own name,
    # so a legacy invoice can finally follow a term added since (#664).
    if pick is not None:
        invoice.payment_term_id = picked_term_id(db, invoice.terms, pick)
    # Exempt with no copy of its job's certificate yet (or on another job
    # now), it takes one; a copy already taken stays as it was (#864).
    refresh_certificate_copy(db, invoice, invoice.job_id != previous_job_id)
    # Terms changed (or a pick) and no due date sent: recompute it from the
    # new rule, as bills.py does (#664). A recomputed date before the
    # invoice date (Net -5) is refused, as on create.
    if (terms_changed or pick is not None) and "due_date" not in update_data:
        invoice.due_date = document_due_date(db, invoice)
        refuse_due_before_date(invoice.date, invoice.due_date)
    # Moved to another customer: the Bill To whole is the new customer's
    # payer's as of now, as create makes it, the street with the name and
    # country, and the ship-to the new customer's with its country; an
    # address part sent with the move wins over the one copied, "" or null
    # blanking it (2.31.1 gate, W-59, W-72; round 3). An edit that keeps
    # the customer keeps the Bill To the invoice was made with, but for the
    # address parts it sends (set above).
    if invoice.customer_id != previous_customer_id:
        sent = {k: v for k, v in update_data.items() if k in INVOICE_ADDRESS_FIELDS}
        moved_to = db.get(Customer, invoice.customer_id)
        for key, val in invoice_addresses(db, moved_to, sent).items():
            setattr(invoice, key, val)

    # The SPA always sends due_date now (a field added in the UX pass). An
    # explicitly-cleared field arrives as null, which exclude_unset lets
    # through — without this, clearing the box would wipe the stored due
    # date to NULL. Mirror the create path: derive it from terms + date.
    if "due_date" in update_data and invoice.due_date is None:
        invoice.due_date = document_due_date(db, invoice)

    # Date changes synchronize owned headers above without replacing splits.
    # Other accounting changes reuse the shared invoice posting authority.
    if needs_recompute:
        # Phase 11 (audit fix): snapshot the OLD lines before we rebuild so
        # we can post compensating inventory movements for the delta.
        from app.services.inventory_hooks import (
            snapshot_invoice_lines,
            reconcile_invoice_inventory_delta,
        )

        old_line_snapshot = (
            snapshot_invoice_lines(invoice) if data.lines is not None else None
        )

        if data.lines is not None:
            # each old line leaves a DELETE event with its amounts (#289)
            audited_bulk_delete(
                db, db.query(InvoiceLine).filter(InvoiceLine.invoice_id == invoice_id)
            )
            db.flush()
            line_rows = []
            for i, line_data in enumerate(data.lines):
                line_rows.append(
                    InvoiceLine(
                        invoice_id=invoice_id,
                        item_id=line_data.item_id,
                        description=line_data.description,
                        quantity=line_data.quantity,
                        rate=line_data.rate,
                        amount=_q(
                            Decimal(str(line_data.quantity))
                            * Decimal(str(line_data.rate))
                        ),
                        class_name=line_data.class_name,
                        class_id=line_data.class_id,
                        job_id=line_data.job_id,
                        cost_code_id=line_data.cost_code_id,
                        cost_type=line_data.cost_type,
                        is_taxable=(
                            line_data.is_taxable
                            if line_data.is_taxable is not None
                            else True
                        ),
                        line_order=i,
                        **in_category[i],
                    )
                )
            db.add_all(line_rows)
            db.flush()
            # the costs the new lines bill (#1206); the old lines' links
            # went with the old lines, each a DELETE in the audit log
            job_cost_billing.write_links(db, invoice, data.lines, line_rows)
            # Reload so invoice.lines reflects the new rows
            db.refresh(invoice)
            if any(in_category):
                # their rows carry the accounts their categories post to
                effective_lines = line_rows
        invoice.subtotal = subtotal
        invoice.tax_amount = tax_amount
        invoice.total = total
        settled(db, invoice)

        # Keep the existing journal identity while reusing create's posting
        # path. An edit crossing $0 in either direction is handled: an invoice
        # that had no journal (a $0 one) gets a fresh one when it gains a
        # total, and one edited down to $0 drops its now-empty header rather
        # than leave a husk behind. An invoice the QBO import created is
        # posted once, by the adopting branch below — posting it here too
        # would count its A/R twice.
        if not adopting and not draft:
            from app.models.transactions import Transaction

            old_txn = (
                db.get(Transaction, invoice.transaction_id)
                if invoice.transaction_id
                else None
            )
            if old_txn:
                _reverse_and_delete_journal(db, old_txn.id)
            new_txn = _post_invoice_journal(
                db,
                invoice,
                effective_lines,
                invoice_customer_name(invoice) or "",
                existing_transaction=old_txn,
            )
            if new_txn is None and old_txn is not None:
                db.delete(old_txn)
            invoice.transaction_id = new_txn.id if new_txn is not None else None

        # Phase 11 (audit fix): post compensating inventory movements for
        # lines that changed. No-op if nothing was inventory-tracked.
        if old_line_snapshot is not None and not draft:
            reconcile_invoice_inventory_delta(
                db,
                invoice,
                old_line_snapshot,
                txn_date=invoice.date,
            )

        # A late fee has its own A/R posting that the repost above leaves
        # standing; the invoice owes it still, so the A/R Aging ties to 1100.
        from app.services.open_balances import standing_late_fee

        fee = standing_late_fee(db, invoice.id)
        if fee:
            invoice.subtotal += fee
            invoice.total += fee
            settled(db, invoice)

    if adopting:
        txn = _post_invoice_journal(
            db,
            invoice,
            list(invoice.lines),
            invoice_customer_name(invoice) or "",
            balance_on_income=True,
        )
        invoice.transaction_id = txn.id if txn is not None else None

    # One payment-derived decision for total edits and status-only requests,
    # from the figures the database gave. Unpaid invoices retain the
    # explicitly supported open/sent lifecycle; a draft stays one until it
    # is posted.
    if not draft and (needs_recompute or status_requested):
        if invoice.balance_due == 0 and invoice.amount_paid >= invoice.total:
            invoice.status = InvoiceStatus.PAID
        elif invoice.amount_paid > 0:
            invoice.status = InvoiceStatus.PARTIAL
        elif requested_status in (InvoiceStatus.OPEN, InvoiceStatus.SENT):
            invoice.status = requested_status
        elif invoice.status not in (InvoiceStatus.OPEN, InvoiceStatus.SENT):
            invoice.status = InvoiceStatus.SENT

    _check_fair_value(invoice.fair_value_amount, invoice.total)
    db.commit()
    db.refresh(invoice)
    resp = InvoiceResponse.model_validate(invoice)
    DocumentTerms(db, "invoice").fill(resp, invoice)
    if invoice.customer:
        resp.customer_name = invoice_customer_name(invoice)
    resp.contact_name = attention.printed_name(invoice)
    resp.warnings = stock_warnings
    note_certificate(
        db,
        resp,
        invoice.customer,
        invoice.date,
        invoice.job_id,
        bool(invoice.tax_exempt),
    )
    fill_last_emailed(db, [resp])
    return resp
