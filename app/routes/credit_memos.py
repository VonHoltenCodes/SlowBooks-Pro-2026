# ============================================================================
# Credit Memos — issue credits, apply to invoices
# Feature 5: DR Income, DR Sales Tax, CR AR — reverses invoice entry
# ============================================================================

from app.routes._print import print_html
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import Numeric, select, type_coerce
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy.exc import IntegrityError

from app.database import get_db
from app.models.transactions import Transaction
from app.routes._helpers import clamp_pagination
from app.models.credit_memos import (
    CreditMemo,
    CreditMemoLine,
    CreditMemoStatus,
    CreditApplication,
)
from app.models.invoices import Invoice, InvoiceStatus
from app.services import whole_quantities
from app.services.draft_invoices import refuse_if_draft
from app.models.contacts import Customer
from app.models.items import Item
from app.schemas.credit_memos import (
    CreditMemoCreate,
    CreditMemoResponse,
    CreditApplicationCreate,
    CreditApplicationResponse,
)
from app.schemas.common import BIGINT_MAX
from app.schemas.customer_refunds import CreditRefundCreate, CreditRefundOut
from app.services import attention, customer_refunds, request_keys
from app.services.audit import _actor
from app.services.returned_checks import is_returned
from app.services.accounting import (
    create_journal_entry,
    get_ar_account_id,
    get_default_income_account_id,
    get_sales_tax_account_id,
    compute_line_totals,
    refuse_total_past_column,
    _q,
)
from app.routes.invoices.helpers import confirm_zero_total, resolve_line_taxable
from app.services.closing_date import check_closing_date
from app.services.jobs_service import refuse_other_customers_jobs
from app.services.sub_customers import refuse_unless_pays_for
from app.services.numbering import next_credit_memo_number
from app.services.settings_service import (
    default_sales_tax_rate,
    get_all_settings as get_settings,
)
from app.services.request_utils import content_disposition
from app.services.tax_exemption import note_certificate
from app.services.stored_figures import settled

router = APIRouter(prefix="/api/credit-memos", tags=["credit_memos"])


@router.get("", response_model=list[CreditMemoResponse])
def list_credit_memos(
    customer_id: int = None,
    status: str = None,
    skip: int = 0,
    limit: int = 500,
    db: Session = Depends(get_db),
):
    skip, limit = clamp_pagination(skip, limit)
    # Eager-load .customer and .lines to avoid N+1 during model_validate.
    q = db.query(CreditMemo).options(
        joinedload(CreditMemo.customer),
        selectinload(CreditMemo.lines),
    )
    if customer_id:
        q = q.filter(CreditMemo.customer_id == customer_id)
    if status:
        q = q.filter(CreditMemo.status == status)
    memos = (
        q.order_by(CreditMemo.date.desc(), CreditMemo.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    refunded = customer_refunds.refunded(
        db, customer_refunds.CREDIT_MEMO_REFUND, [m.id for m in memos]
    )
    results = []
    for m in memos:
        resp = CreditMemoResponse.model_validate(m)
        resp.amount_refunded = refunded.get(m.id, Decimal("0"))
        if m.customer:
            resp.customer_name = m.customer.name
        results.append(resp)
    return results


@router.get("/{cm_id}", response_model=CreditMemoResponse)
def get_credit_memo(cm_id: int, db: Session = Depends(get_db)):
    cm = db.query(CreditMemo).filter(CreditMemo.id == cm_id).first()
    if not cm:
        raise HTTPException(status_code=404, detail="Credit memo not found")
    resp = CreditMemoResponse.model_validate(cm)
    if cm.customer:
        resp.customer_name = cm.customer.name
    resp.applied_invoices = [
        CreditApplicationResponse(
            invoice_id=app_row.invoice_id,
            invoice_number=invoice.invoice_number,
            amount=app_row.amount,
        )
        for app_row, invoice in (
            db.query(CreditApplication, Invoice)
            .join(Invoice, Invoice.id == CreditApplication.invoice_id)
            .filter(CreditApplication.credit_memo_id == cm.id)
            .order_by(CreditApplication.id)
            .all()
        )
    ]
    refunds = customer_refunds.live_refunds(
        db, customer_refunds.CREDIT_MEMO_REFUND, [cm.id]
    )
    resp.refunds = [CreditRefundOut.model_validate(r) for r in refunds]
    resp.amount_refunded = sum((r.amount for r in refunds), Decimal("0"))
    return resp


def _memo_or_404(db: Session, cm_id: int) -> CreditMemo:
    cm = db.query(CreditMemo).filter(CreditMemo.id == cm_id).first()
    if not cm:
        raise HTTPException(status_code=404, detail="Credit memo not found")
    return cm


@router.get("/{cm_id}/pdf")
def credit_memo_pdf(cm_id: int, db: Session = Depends(get_db)):
    """The credit memo as a PDF, to send to the customer."""
    from app.services.pdf_service import generate_credit_memo_pdf

    cm = _memo_or_404(db, cm_id)
    pdf_bytes = generate_credit_memo_pdf(cm, get_settings(db))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": content_disposition(
                f"CreditMemo_{cm.memo_number}.pdf"
            )
        },
    )


@router.get("/{cm_id}/print-preview")
def credit_memo_print_preview(cm_id: int, db: Session = Depends(get_db)):
    """The same page as the PDF, opened with the browser's print dialog."""
    from app.services.pdf_service import render_credit_memo_html

    cm = _memo_or_404(db, cm_id)
    html_str = render_credit_memo_html(cm, get_settings(db))
    html_str = print_html(html_str)
    return HTMLResponse(content=html_str)


def _keyed_body(data) -> dict:
    """The body an Idempotency-Key is compared by: its values, so a quantity
    of 1 and of 1.0 are the same request (quantities, rates and applied
    amounts are floats here, whose defaults are written 1 and whose sent
    values 1.0; as Decimals they read alike). Every number is read so, a
    whole one included, since a default is a whole number as written."""

    def values(value):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return Decimal(str(value))
        if isinstance(value, dict):
            return {k: values(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [values(v) for v in value]
        return value

    return values(data.model_dump())


@router.post("", response_model=CreditMemoResponse, status_code=201)
def create_credit_memo(
    data: CreditMemoCreate,
    db: Session = Depends(get_db),
    request: Request = None,
    response: Response = None,
):
    """Make a credit memo. An `Idempotency-Key` header makes the request safe
    to send again, as it does a payment: the same key with the same body
    answers with the first credit memo (`X-Replayed: true`) and makes nothing
    more, and the same key with another body is refused."""
    # A program that works offline sends what it queued again after a dropped
    # connection (#1985). A caller inside the program passes no request.
    replay = request_keys.reserve(
        db,
        request,
        "POST /api/credit-memos",
        _keyed_body(data),
        _actor(db),
        what="credit memo",
    )
    if replay is not None and not isinstance(replay, request_keys.Reservation):
        return replay
    check_closing_date(db, data.date)

    customer = db.query(Customer).filter(Customer.id == data.customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    # the Attn contact (#1231): one of the customer's active contacts, saved
    # with its name
    contact = attention.for_new(db, customer, data.contact_id)
    # The job, on the header or a line, is this customer's (NEW-36).
    refuse_other_customers_jobs(db, customer.id, data.job_id, data.lines, "credit memo")
    # a line's cost code and type are on the chart (#1055)
    from app.services.job_costing import refuse_unknown_line_costs

    refuse_unknown_line_costs(db, data.lines)
    # a whole-only item's quantity (#1885)
    whole_quantities.refuse_fractional_lines(db, data.lines)

    # A memo that credits an invoice takes that invoice's tax rate unless
    # it states its own: the tax goes back the way it was charged. It
    # defaulted to 0%, so returned taxable goods were credited without
    # their tax unless the user remembered (2.17.3 exploratory W-L14, F14).
    tax_rate = data.tax_rate
    # a credit on an exempt invoice gives back no tax: it charged none (#864)
    exempt = False
    if data.original_invoice_id is not None:
        original = db.get(Invoice, data.original_invoice_id)
        if original is None:
            raise HTTPException(status_code=404, detail="Invoice not found")
        refuse_if_draft(db, original)
        # The customer's own invoice, or one of a sub-customer billed with
        # it (#638): a credit is routed the way a payment is.
        refuse_unless_pays_for(db, data.customer_id, original, "credit memo")
        if tax_rate is None:
            # The invoice's rate as stored: the model reads an empty rate as
            # 0 (#1366), but an empty one falls through to the Default Tax
            # Rate below, as it always has, so the credit still gives back
            # tax the invoice charged.
            tax_rate = db.execute(
                select(type_coerce(Invoice.tax_rate, Numeric(7, 6))).where(
                    Invoice.id == original.id
                )
            ).scalar()
        exempt = bool(original.tax_exempt)
    if tax_rate is None:
        # no invoice named and no rate sent: the company's Default Tax Rate,
        # as the Credit Memo form starts (#1129); it was 0
        tax_rate = default_sales_tax_rate(db)

    # Tax follows the lines the way an invoice's does: an item's own flag,
    # and nothing at all for a non-taxable customer or an exempt invoice.
    resolve_line_taxable(db, data.lines, customer, exempt)
    subtotal, tax_amount, total = compute_line_totals(data.lines, tax_rate)
    # lines that fit can still come past the column once tax is added
    refuse_total_past_column(subtotal, tax_amount, total)
    confirm_zero_total(total, data.allow_zero_total, "credit memo")

    cm = None
    # Retry the number assignment a few times — next_credit_memo_number is just
    # MAX+1 (no row-level lock), so two concurrent creates can both compute
    # the same number and one will hit the credit_memos.memo_number UNIQUE
    # constraint at flush (mirrors the invoice-number retry).
    for _ in range(10):
        cm = CreditMemo(
            memo_number=next_credit_memo_number(db),
            customer_id=data.customer_id,
            date=data.date,
            original_invoice_id=data.original_invoice_id,
            subtotal=subtotal,
            tax_rate=tax_rate,
            tax_amount=tax_amount,
            total=total,
            notes=data.notes,
            contact_id=contact["contact_id"],
            contact_name=contact["contact_name"],
            class_id=data.class_id,
            job_id=data.job_id,
            status=CreditMemoStatus.ISSUED,
        )
        db.add(cm)
        try:
            db.flush()
            break
        except IntegrityError as e:
            if "memo_number" not in str(e.orig).lower():
                raise
            db.rollback()
            cm = None
    if cm is None:
        raise HTTPException(
            status_code=503,
            detail="Could not assign a credit memo number — please retry.",
        )

    ar_id = get_ar_account_id(db)
    default_income_id = get_default_income_account_id(db)
    tax_account_id = get_sales_tax_account_id(db)
    journal_lines = []

    for i, line_data in enumerate(data.lines):
        # Round per line to match the rounded `total` used for the A/R credit
        # below — otherwise sub-cent rates make the JE unbalanced and 500
        # (same class as the invoice JE rounding bug).
        amt = _q(Decimal(str(line_data.quantity)) * Decimal(str(line_data.rate)))
        db.add(
            CreditMemoLine(
                credit_memo_id=cm.id,
                item_id=line_data.item_id,
                description=line_data.description,
                quantity=line_data.quantity,
                rate=line_data.rate,
                amount=amt,
                class_id=line_data.class_id,
                job_id=line_data.job_id,
                cost_code_id=line_data.cost_code_id,
                cost_type=line_data.cost_type,
                line_order=i,
            )
        )
        if amt > 0:
            income_id = default_income_id
            if line_data.item_id:
                item = db.query(Item).filter(Item.id == line_data.item_id).first()
                if item and item.income_account_id:
                    income_id = item.income_account_id
            if income_id:
                journal_lines.append(
                    {
                        "account_id": income_id,
                        "debit": amt,
                        "credit": Decimal("0"),
                        "description": line_data.description or "",
                        # the line's own class and job (#640); None takes
                        # the memo's in create_journal_entry, as the tax
                        # and A/R lines below do
                        "class_id": line_data.class_id,
                        "job_id": line_data.job_id,
                        # the cost code and type whose revenue it takes back
                        # (#1055); the account is the item's
                        "cost_code_id": line_data.cost_code_id,
                        "cost_type": line_data.cost_type,
                    }
                )

    # DR Sales Tax Payable if tax
    if tax_amount > 0 and tax_account_id:
        journal_lines.append(
            {
                "account_id": tax_account_id,
                "debit": tax_amount,
                "credit": Decimal("0"),
                "description": "Sales tax credit",
            }
        )

    # CR Accounts Receivable
    if ar_id and journal_lines:
        journal_lines.append(
            {
                "account_id": ar_id,
                "debit": Decimal("0"),
                "credit": total,
                "description": f"Credit Memo {cm.memo_number}",
            }
        )
        txn = create_journal_entry(
            db,
            data.date,
            f"Credit Memo {cm.memo_number} - {customer.name}",
            journal_lines,
            source_type="credit_memo",
            source_id=cm.id,
            class_id=cm.class_id,
            job_id=cm.job_id,
        )
        cm.transaction_id = txn.id

    # A credit memo for returned stock puts the quantity back on the shelf
    # and the cost of what came back on Inventory, off COGS (#641): one
    # entry per memo, at the original sale's cost when the memo names the
    # invoice, else the item's average cost.
    db.flush()
    db.refresh(cm)
    from app.services.inventory_hooks import post_return_for_credit_memo

    post_return_for_credit_memo(db, cm, txn_date=data.date)

    # the answer is built before the commit, so a request key keeps it in
    # the same transaction as the credit memo (#1985)
    db.flush()
    db.refresh(cm)
    resp = CreditMemoResponse.model_validate(cm)
    resp.customer_name = customer.name
    note_certificate(db, resp, customer, cm.date, cm.job_id, exempt)
    request_keys.finish(db, replay, 201, resp.model_dump(mode="json"), response)
    db.commit()
    return resp


@router.post("/{cm_id}/apply")
def apply_credit(
    cm_id: int,
    data: CreditApplicationCreate,
    db: Session = Depends(get_db),
    request: Request = None,
    response: Response = None,
):
    """Apply credit memo to an invoice. An `Idempotency-Key` header makes the
    request safe to send again: the same key with the same body answers as
    the first time (`X-Replayed: true`) and applies nothing more, and the
    same key with another body is refused."""
    # sent again after a dropped connection, the credit is applied once (#1985)
    replay = request_keys.reserve(
        db,
        request,
        f"POST /api/credit-memos/{cm_id}/apply",
        _keyed_body(data),
        _actor(db),
        what="credit application",
    )
    if replay is not None and not isinstance(replay, request_keys.Reservation):
        return replay
    # Lock both rows for the read-check-write. Two concurrent applies of the
    # same credit memo would otherwise both read the same balance_remaining
    # and both pass the check, double-spending the credit, and so would an
    # apply beside a refund. The write takes SQLite's lock; the read is a
    # real row lock on Postgres.
    _claim(db, cm_id)
    cm = db.query(CreditMemo).filter(CreditMemo.id == cm_id).with_for_update().first()
    if not cm:
        raise HTTPException(status_code=404, detail="Credit memo not found")
    if cm.status == CreditMemoStatus.VOID:
        raise HTTPException(status_code=400, detail="Credit memo is voided")

    invoice = (
        db.query(Invoice)
        .filter(Invoice.id == data.invoice_id)
        .with_for_update()
        .first()
    )
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    # A voided invoice owes nothing, so the balance check below refused it
    # as "Amount exceeds invoice balance"; say what it is, as vendor
    # credits do for a voided bill.
    from app.services.donor_documents import an_invoice, invoice_name
    from app.services.terminology import said, terms_from_db

    # the document by its own name: a nonprofit's pledge is a Pledge
    doc = invoice_name(invoice, terms_from_db(db))
    refuse_if_draft(db, invoice)
    if invoice.status == InvoiceStatus.VOID:
        raise HTTPException(
            status_code=400,
            detail=said(
                "{} {} is voided, so no credit can be applied to it.",
                doc,
                invoice.invoice_number,
            ),
        )
    # A credit belongs to one customer: it pays down that customer's invoices
    # only (the payment-side rule, #189), and those of a sub-customer billed
    # with it (#638), as a payment does.
    refuse_unless_pays_for(db, cm.customer_id, invoice, "credit memo")
    # Stripe would still ask for the whole of an invoice it sent (#1692)
    from app.services.stripe_invoicing import refuse_payment

    refuse_payment(db, invoice)

    # A credit memo is in the home currency (it has no currency of its
    # own), so it can pay a home-currency invoice only — the payment-side
    # rule. Applying $50 of credit to a EUR invoice took EUR 50 off it.
    # And an amount must be more than zero: a negative one put credit back
    # on the memo and the balance back on the invoice, past what they were.
    from app.services.currency import document_currency, home_currency

    home = home_currency(db)
    if document_currency(invoice, db) != home:
        raise HTTPException(
            status_code=400,
            detail=said(
                "{} {} is in {}, and credit memo {} is in {}. A credit pays {}"
                " in its own currency only.",
                doc,
                invoice.invoice_number,
                document_currency(invoice, db),
                cm.memo_number,
                home,
                # "a pledge" on a nonprofit, never "an pledge"
                an_invoice(terms_from_db(db)),
            ),
        )
    if Decimal(str(data.amount)) <= 0:
        raise HTTPException(
            status_code=400, detail="Enter an amount more than zero to apply."
        )
    if Decimal(str(data.amount)) > cm.balance_remaining:
        raise HTTPException(status_code=400, detail="Amount exceeds credit balance")
    if Decimal(str(data.amount)) > invoice.balance_due:
        # the invoice by its own name (said keeps it through the boundary's
        # vocabulary swap): a nonprofit's program-fee invoice is no pledge
        raise HTTPException(
            status_code=400, detail=said("Amount exceeds {} balance", doc.lower())
        )

    db.add(
        CreditApplication(
            credit_memo_id=cm.id,
            invoice_id=data.invoice_id,
            amount=data.amount,
        )
    )

    settled(db, cm, invoice)
    if cm.balance_remaining < 0:
        raise HTTPException(status_code=400, detail="Amount exceeds credit balance")
    if invoice.balance_due < 0:
        raise HTTPException(
            status_code=400, detail=said("Amount exceeds {} balance", doc.lower())
        )

    resp = {"message": f"Applied {data.amount} to invoice {invoice.invoice_number}"}
    request_keys.finish(db, replay, 200, resp, response)
    db.commit()
    return resp


def _claim(db: Session, cm_id: int) -> None:
    customer_refunds.claim(
        db,
        CreditMemo,
        cm_id,
        "Another change to this credit memo is being saved; try again in a moment.",
    )


@router.post("/{cm_id}/refund", response_model=CreditMemoResponse, status_code=201)
def refund_credit_memo(
    cm_id: int = Path(ge=1, le=BIGINT_MAX),
    data: CreditRefundCreate = ...,
    allow_duplicate_check_number: bool = Query(False),
    request: Request = None,
    response: Response = None,
    db: Session = Depends(get_db),
):
    """Pay the customer back what is left of a credit memo (#1840), all of it
    or some: Accounts Receivable is debited and the bank or card account
    credited, dated the day the money went out."""
    replay = request_keys.reserve(
        db,
        request,
        f"POST /api/credit-memos/{cm_id}/refund",
        data.model_dump(),
        _actor(db),
    )
    if replay is not None and not isinstance(replay, request_keys.Reservation):
        return replay
    customer_refunds.post_refund(
        db,
        customer_refunds.CREDIT_MEMO_REFUND,
        cm_id,
        data,
        allow_duplicate_check_number,
    )
    resp = get_credit_memo(cm_id, db)
    request_keys.finish(db, replay, 201, resp.model_dump(mode="json"), response)
    db.commit()
    return resp


@router.post("/{cm_id}/refunds/{refund_id}/void", response_model=CreditMemoResponse)
def void_credit_memo_refund(
    cm_id: int = Path(ge=1, le=BIGINT_MAX),
    refund_id: int = Path(ge=1, le=BIGINT_MAX),
    db: Session = Depends(get_db),
):
    """Void a refund: its entry is reversed and the credit is the customer's
    again."""
    customer_refunds.void_refund(
        db, customer_refunds.CREDIT_MEMO_REFUND, cm_id, refund_id
    )
    resp = get_credit_memo(cm_id, db)
    db.commit()
    return resp


@router.post("/{cm_id}/void", response_model=CreditMemoResponse)
def void_credit_memo(cm_id: int, db: Session = Depends(get_db)):
    """Reverse a credit memo: put every application back on its invoice,
    post the mirror-image entry, return any inventory the memo took back,
    and mark it void. This is also how a mistaken write-off is undone."""

    _claim(db, cm_id)
    cm = db.query(CreditMemo).filter(CreditMemo.id == cm_id).with_for_update().first()
    if not cm:
        raise HTTPException(status_code=404, detail="Credit memo not found")
    if cm.status == CreditMemoStatus.VOID:
        raise HTTPException(status_code=400, detail="Credit memo is already void")
    # A discount taken in Receive Payments goes with its payment (#664). One
    # the bank returned (#1841) can't be voided, so its discount can be.
    if cm.discount_payment_id is not None and not is_returned(
        db, cm.discount_payment_id
    ):
        raise HTTPException(
            status_code=409,
            detail=(
                f"Credit memo {cm.memo_number} is the early-payment discount "
                "taken with a payment; void that payment to undo it."
            ),
        )
    customer_refunds.refuse_if_refunded(
        db, customer_refunds.CREDIT_MEMO_REFUND, cm.id, "voided or changed"
    )
    void_credit_memo_unchecked(db, cm)
    db.commit()
    db.refresh(cm)
    resp = CreditMemoResponse.model_validate(cm)
    resp.customer_name = cm.customer.name if cm.customer else None
    return resp


def void_credit_memo_unchecked(db: Session, cm: CreditMemo) -> None:
    """The void itself, flushed and not committed; a payment voiding the
    discount it took calls this."""
    from app.services.accounting import all_lines, reversing_lines
    from app.services.inventory_hooks import reverse_return_for_credit_memo

    check_closing_date(db, cm.date, document=f"Credit memo {cm.memo_number}")

    freed = []
    for app_row in list(cm.applications):
        invoice = (
            db.query(Invoice)
            .filter(Invoice.id == app_row.invoice_id)
            .with_for_update()
            .first()
        )
        if invoice:
            freed.append(invoice)
        db.delete(app_row)
    settled(db, *freed)

    if cm.transaction_id:
        txn = db.query(Transaction).filter(Transaction.id == cm.transaction_id).first()
        if txn is not None:
            create_journal_entry(
                db,
                cm.date,
                f"VOID Credit Memo {cm.memo_number}",
                # every line, an early-payment discount's cash ones too
                reversing_lines(all_lines(db, txn.id)),
                source_type="credit_memo_void",
                source_id=cm.id,
                class_id=cm.class_id,
                job_id=cm.job_id,
            )

    # The stock the memo took back goes out again and its cost entry is
    # reversed, each return movement mirrored at its own cost (#641).
    reverse_return_for_credit_memo(db, cm, txn_date=cm.date)

    cm.status = CreditMemoStatus.VOID
    settled(db, cm)


@router.post("/{cm_id}/replace", response_model=CreditMemoResponse)
def replace_credit_memo(
    cm_id: int, data: CreditMemoCreate, db: Session = Depends(get_db)
):
    """Change a credit memo (#689): void it and post `data` in its place, the
    two linked, under the void's refusals."""
    from app.services.replace_transaction import replace

    return replace(db, "credit_memo", cm_id, data)
