# ============================================================================
# Bill Payments — pay bills (AP), DR AP (2000), CR Bank
# Feature 1 continued: Pay Bills workflow
# ============================================================================

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from sqlalchemy.orm import Session, joinedload, selectinload

from app.services.terminology import said
from app.database import get_db
from app.models.bills import (
    Bill,
    BillPayment,
    BillPaymentAllocation,
    BillPaymentLedgerApplication,
    BillStatus,
)
from app.models.contacts import Vendor
from app.models.transactions import TransactionLine
from app.schemas.bills import (
    BillPaymentCreate,
    BillPaymentDiscountAdd,
    BillPaymentDiscountResponse,
    BillPaymentMemoUpdate,
    BillPaymentNumberUpdate,
    BillPaymentResponse,
)
from app.services.accounting import (
    _q,
    all_lines,
    create_journal_entry,
    get_ap_account_id,
    get_checking_account_id,
    void_line_memo,
)
from app.services.check_numbers import check_written, refuse_duplicate
from app.services.closing_date import check_closing_date
from app.services.dimensions import require_dimensions
from app.services import request_keys
from app.services.audit import _actor
from app.services.bill_holds import held_message, refuse_if_draft, refuse_if_held
from app.services.stored_figures import settled
from app.services import ledger_applications, program_holds
from app.schemas.common import BIGINT_MAX

router = APIRouter(prefix="/api/bill-payments", tags=["bill_payments"])


@router.get("", response_model=list[BillPaymentResponse])
def list_bill_payments(
    vendor_id: int = None, bill_id: int = None, db: Session = Depends(get_db)
):
    """`?bill_id=` lists the payments applied to one bill (its view offers
    Void on each — a paid bill's payment could not be voided on screen)."""
    q = db.query(BillPayment).options(
        joinedload(BillPayment.vendor),
        selectinload(BillPayment.allocations),
        selectinload(BillPayment.ledger_applications)
        .joinedload(BillPaymentLedgerApplication.line)
        .joinedload(TransactionLine.transaction),
    )
    if vendor_id:
        q = q.filter(BillPayment.vendor_id == vendor_id)
    if bill_id:
        q = q.filter(
            BillPayment.id.in_(
                db.query(BillPaymentAllocation.bill_payment_id).filter(
                    BillPaymentAllocation.bill_id == bill_id
                )
            )
        )
    payments = q.order_by(BillPayment.date.desc(), BillPayment.id.desc()).all()
    results = []
    for p in payments:
        resp = _validated(db, p)
        if p.vendor:
            resp.vendor_name = p.vendor.name
        _fill_can_take(db, p, resp)
        results.append(resp)
    return results


@router.get("/{bill_payment_id}", response_model=BillPaymentResponse)
def get_bill_payment(bill_payment_id: int, db: Session = Depends(get_db)):
    """One bill payment and the bills it paid. The bank register links a
    bill payment here (#/bill-payments/{id}); the link said "Page not
    found"."""
    p = (
        db.query(BillPayment)
        .options(joinedload(BillPayment.vendor), selectinload(BillPayment.allocations))
        .filter(BillPayment.id == bill_payment_id)
        .first()
    )
    if not p:
        raise HTTPException(status_code=404, detail="Bill payment not found")
    resp = _validated(db, p)
    if p.vendor:
        resp.vendor_name = p.vendor.name
    resp.discounts = _discounts(db, p)
    _fill_can_take(db, p, resp)
    return resp


def _validated(db: Session, payment: BillPayment) -> BillPaymentResponse:
    """The payment as the screens read it, its class named (#686)."""
    resp = BillPaymentResponse.model_validate(payment)
    if payment.class_id:
        from app.models.classes import TxnClass

        cls = db.get(TxnClass, payment.class_id)
        resp.class_name = cls.name if cls else None
    return resp


def _default_pay_from_account_id(db: Session) -> int | None:
    """The active bank or credit card account Settings names as the default
    pay-from account (#1457), or None when unset or no longer offered."""
    from app.models.accounts import Account
    from app.services.settings_service import get_setting_raw

    text = str(get_setting_raw(db, "default_pay_from_account_id") or "").strip()
    acct = db.get(Account, int(text)) if text.isdigit() else None
    if acct is None or not acct.bank_kind or acct.is_active is False:
        return None
    return acct.id


def _checking_fallback_account_id(db: Session) -> int:
    """Checking (1000), for a payment that names no account in a company
    with no active default pay-from account. An inactive Checking is not
    paid from (#1906: the payment posted to it all the same): the payment
    is refused with what to send or set, before anything is written. A
    chart without 1000 is the 409 it was (#284)."""
    from app.models.accounts import Account

    checking_id = get_checking_account_id(db)
    acct = db.get(Account, checking_id)
    if acct is not None and acct.is_active is False:
        raise HTTPException(
            status_code=400,
            detail=(
                "No pay-from account was named, the company has no active "
                f"default pay-from account, and {acct.account_number} "
                f"{acct.name} is inactive. Send pay_from_account_id with an "
                "active bank or credit card account, or choose one under "
                "Settings → Connections → Bill Payments → Default pay-from "
                "account. Nothing was saved."
            ),
        )
    return checking_id


def _fill_can_take(
    db: Session, payment: BillPayment, resp: BillPaymentResponse
) -> None:
    """Mark on each allocation whether Pay Bills may offer "Take discount"
    (#665). The response keeps allocations in the order the model has them,
    so they line up one-for-one."""
    from app.services import early_pay_discounts

    for model, out in zip(payment.allocations, resp.allocations):
        out.can_take_discount = early_pay_discounts.can_take_discount(
            db, model.bill, "bill", payment, False
        )


def _discounts(db: Session, payment: BillPayment) -> list[BillPaymentDiscountResponse]:
    """The early-payment discounts taken with the payment (#664): the
    vendor credits it posted, applied to their bills."""
    from app.models.vendor_credits import VendorCredit, VendorCreditStatus

    rows = []
    for vc in (
        db.query(VendorCredit)
        .filter(
            VendorCredit.discount_bill_payment_id == payment.id,
            VendorCredit.status != VendorCreditStatus.VOID,
        )
        .order_by(VendorCredit.id)
    ):
        rows.append(
            BillPaymentDiscountResponse(
                bill_id=vc.original_bill_id,
                bill_number=vc.original_bill.bill_number if vc.original_bill else None,
                amount=vc.total,
                vendor_credit_id=vc.id,
                credit_number=vc.credit_number,
                account_id=vc.lines[0].account_id if vc.lines else None,
                override=bool(vc.discount_override),
            )
        )
    return rows


def _by_check(payment: BillPayment) -> bool:
    """A payment made by check: its method says so, or it names none (the
    same test the print list makes, check_numbers.unprinted_payments)."""
    return (payment.method or "check") == "check"


@router.post("", response_model=BillPaymentResponse, status_code=201)
def create_bill_payment(
    data: BillPaymentCreate,
    db: Session = Depends(get_db),
    request: Request = None,
    response: Response = None,
    allow_duplicate_check_number: bool = Query(False),
):
    check_closing_date(db, data.date)
    # A retry of a request whose response was lost must not pay the bill
    # twice (#292): an Idempotency-Key header names the intended payment
    replay = request_keys.reserve(
        db, request, "POST /api/bill-payments", data.model_dump(), _actor(db)
    )
    if replay is not None and not isinstance(replay, request_keys.Reservation):
        return replay

    vendor = db.query(Vendor).filter(Vendor.id == data.vendor_id).first()
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")
    # the payment's class (#686): one that exists and is not archived
    require_dimensions(db, data.class_id)

    # A bill a paperwork fact stands for, in a company that lets SlowBooks
    # Pro hold bills (#1569), is held now rather than paid: a certificate of
    # insurance expires by the date alone. The hold is kept, the payment is
    # not made, and the answer is the held bill's sentence. (A payment from
    # the bank feed or a replaced payment meets holds already placed.)
    # A hold SlowBooks Pro placed whose paperwork is now on file is lifted
    # first, with the setting on or off (place rechecks before it places).
    if request is not None:
        asked = {a.bill_id for a in data.allocations}
        newly_held = program_holds.place(
            db,
            db.query(Bill)
            .filter(Bill.id.in_(sorted(asked)), Bill.vendor_id == data.vendor_id)
            .order_by(Bill.id)
            .all(),
        )
        if newly_held:
            if isinstance(replay, request_keys.Reservation):
                db.delete(replay.row)
            db.commit()
            raise HTTPException(status_code=409, detail=held_message(newly_held[0]))

    # A Sub whose certificate of insurance had expired by the payment date is
    # not paid without an explicit override, which the payment records (#553).
    # A Sub with no COI on file only warns in Pay Bills; it is not blocked.
    coi_note = None
    if (
        vendor.vendor_type == "sub"
        and vendor.coi_expires
        and data.date > vendor.coi_expires
    ):
        if not data.coi_override:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"{vendor.name}'s certificate of insurance expired on "
                    f"{vendor.coi_expires.isoformat()}. Get a current one, or "
                    "pay anyway with coi_override and the payment will record "
                    "that it was overridden."
                ),
            )
        coi_note = f"Paid with COI expired {vendor.coi_expires.isoformat()}"

    from app.services.currency import (
        document_currency,
        fx_gain_loss_account_id,
        home_currency,
        resolve_rate,
        to_home,
    )

    pay_currency, pay_rate = resolve_rate(db, data.currency, data.exchange_rate)

    alloc_total = sum(a.amount for a in data.allocations)
    if alloc_total > data.amount:
        raise HTTPException(status_code=400, detail="Allocations exceed payment amount")
    ledger_applications.refuse_over_amount(
        data.amount, alloc_total, data.ledger_applications
    )
    # The early-payment discounts we took (#664) and where they post,
    # checked before anything is written.
    from app.services import early_pay_discounts

    discount_acct = early_pay_discounts.discount_account(
        db,
        data.discount_account_id,
        [a.discount for a in data.allocations],
        data.allow_discount_override,
    )
    # a discount comes with a payment on its bill, said by the bill's number
    for a in data.allocations:
        if a.discount > 0 and a.amount <= 0:
            row = db.get(Bill, a.bill_id)
            early_pay_discounts.refuse_unpaid_discount(
                "bill",
                row.bill_number if row else str(a.bill_id),
                Decimal(str(a.amount)),
                a.discount,
            )

    def _number(bill_id):
        row = db.get(Bill, bill_id)
        return row.bill_number if row else bill_id

    early_pay_discounts.refuse_doubled(data.allocations, "bill_id", "bill", _number)

    # The accounts the journal needs, resolved before anything is written:
    # a missing one is a 409 naming it, with no payment, allocations or
    # bill balances left behind (#284: the default bank answered None
    # when 1000 was missing, and the payment committed without a journal).
    ap_id = get_ap_account_id(db)
    pay_from_id = data.pay_from_account_id or _default_pay_from_account_id(db)
    bank_id = pay_from_id or _checking_fallback_account_id(db)
    # a check number the paying account already has (#481): after the
    # replay check, so a payment sent again answers with itself
    refuse_duplicate(db, bank_id, data.check_number, allow=allow_duplicate_check_number)

    payment = BillPayment(
        vendor_id=data.vendor_id,
        date=data.date,
        amount=data.amount,
        method=data.method,
        check_number=data.check_number,
        pay_from_account_id=pay_from_id,
        notes=data.notes,
        currency=pay_currency,
        exchange_rate=pay_rate,
        coi_override=coi_note is not None,
        coi_override_note=coi_note,
        class_id=data.class_id,
    )
    db.add(payment)
    db.flush()
    # a payment made by check moves the account's next check number
    # (#1911); one made by ACH, cash or card does not, whatever its number
    if _by_check(payment):
        check_written(db, bank_id, data.check_number)

    # Home-currency value of A/P relieved per allocation (at each bill's
    # booked rate) — the realized-FX basis, mirroring the A/R side.
    ap_home_debits: list[Decimal] = []
    applied_bills: list[tuple] = []  # (bill, home amount) for the cash basis
    # (bill, discount, why it was taken against the terms) to post
    discounts: list[tuple] = []
    from app.routes._roles import is_admin

    may_override = request is None or is_admin(request)
    for alloc_data in data.allocations:
        # Row lock for the read-check-write, as the void path below and
        # create_payment already do (GHSA-rm5h-555g-vpjj). No-op on SQLite.
        bill = (
            db.query(Bill)
            .filter(Bill.id == alloc_data.bill_id)
            .with_for_update()
            .first()
        )
        if not bill:
            raise HTTPException(
                status_code=404, detail=f"Bill {alloc_data.bill_id} not found"
            )
        # A payment to one vendor pays that vendor's bills only (the
        # customer-side rule, #189; vendor credits already check this).
        if bill.vendor_id != data.vendor_id:
            raise HTTPException(
                status_code=400,
                detail=f"Bill {bill.bill_number} belongs to a different vendor.",
            )
        if bill.status == BillStatus.VOID:
            raise HTTPException(
                status_code=400,
                detail=f"Bill {bill.bill_number} is voided.",
            )
        # a draft posts nothing yet: paid by no means until it is (#1586)
        refuse_if_draft(bill)
        # a bill on payment hold is paid by no means until released (#1555)
        refuse_if_held(bill)
        if alloc_data.amount > float(bill.balance_due):
            # in the words Receive payment uses for an invoice (W-192); the
            # same bill twice is met here with what the first left due
            raise HTTPException(
                status_code=400,
                detail=(
                    f"${_q(Decimal(str(alloc_data.amount))):,.2f} is more than "
                    f"the ${Decimal(str(bill.balance_due)):,.2f} still due on "
                    + (
                        f"bill {bill.bill_number}."
                        if bill.bill_number
                        else f"the bill of {bill.date:%b %d, %Y}."
                    )
                ),
            )
        discount = _q(alloc_data.discount)
        paying = _q(Decimal(str(alloc_data.amount)))
        if discount > 0 and paying + discount > Decimal(str(bill.balance_due)):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"${paying:,.2f} paid and a ${discount:,.2f} discount is "
                    f"more than the ${Decimal(str(bill.balance_due)):,.2f} still "
                    f"due on bill {bill.bill_number}."
                ),
            )
        # the discount the bill's own terms offer, or the override
        # (an administrator's, recorded with the reason)
        against = early_pay_discounts.check_against_terms(
            db,
            bill,
            "bill",
            bill.bill_number,
            discount,
            bill.total,
            data.date,
            data.allow_discount_override,
            may_override,
        )

        bill_currency = document_currency(bill, db)
        if bill_currency != pay_currency:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Payment currency {pay_currency} does not match bill "
                    f"{bill.bill_number} currency {bill_currency}; pay each "
                    f"currency with a separate payment"
                ),
            )
        ap_home_debits.append(
            to_home(alloc_data.amount, bill.exchange_rate or Decimal("1"))
        )
        applied_bills.append((bill, ap_home_debits[-1]))

        db.add(
            BillPaymentAllocation(
                bill_payment_id=payment.id,
                bill_id=alloc_data.bill_id,
                amount=alloc_data.amount,
            )
        )

        settled(db, bill)
        if bill.balance_due < 0:
            raise HTTPException(
                status_code=409,
                detail=f"Bill {bill.bill_number} would be over-applied",
            )
        if discount > 0:
            early_pay_discounts.refuse_foreign(
                bill, bill_currency, home_currency(db), bill.bill_number, "bill"
            )
            discounts.append((bill, discount, against))

    # The discounts post once every row has passed (#665): a refused row
    # never leaves a numbered credit behind.
    for bill, discount, against in discounts:
        early_pay_discounts.post_vendor_discount(
            db, payment, bill, discount, discount_acct, against
        )
    early_pay_discounts.record_override(
        payment, [a for _b, _d, a in discounts if a], _actor(db)
    )

    # The check's memo line (#602) as Settings, Check Printing, Check memo
    # chooses (#800): the bills' references, one bill's memo, or nothing.
    # A memo typed on the payment wins, and stays editable before printing.
    if not (data.notes or "").strip() and applied_bills:
        from app.services import check_memo

        payment.notes = check_memo.memo_for_bills(
            check_memo.choice(db), [b for b, _home in applied_bills], vendor.name
        )

    # Journal: DR AP, CR Bank — always; the accounts were resolved above
    if True:
        # Cash paid, in home currency at the payment-date rate; A/P
        # relieved at each bill's BOOKED rate. Unallocated remainder (a
        # vendor prepayment) has no booking rate yet, so it relieves at
        # the payment rate.
        cash_home = to_home(data.amount, pay_rate)
        unallocated = Decimal(str(data.amount)) - Decimal(str(alloc_total))
        ap_home = sum(ap_home_debits, Decimal("0")) + to_home(unallocated, pay_rate)
        # The payment's class (#686) goes on its own lines, not the
        # header: the cash basis keeps the bills' classes.
        journal_lines = [
            {
                "account_id": ap_id,
                "debit": ap_home,
                "credit": Decimal("0"),
                "description": f"Bill payment to {vendor.name}",
                "class_id": payment.class_id,
            },
            {
                "account_id": bank_id,
                "debit": Decimal("0"),
                "credit": cash_home,
                "description": f"Bill payment to {vendor.name}",
                "class_id": payment.class_id,
            },
        ]
        # Realized FX: settling A/P cheaper than booked = gain (credit),
        # dearer = loss (debit). Mirror of the customer-payment side.
        residual = ap_home - cash_home
        if residual != 0:
            fx_id = fx_gain_loss_account_id(db)
            journal_lines.append(
                {
                    "account_id": fx_id,
                    "debit": -residual if residual < 0 else Decimal("0"),
                    "credit": residual if residual > 0 else Decimal("0"),
                    "description": f"Realized FX on bill payment to {vendor.name}",
                    "class_id": payment.class_id,
                }
            )
        txn = create_journal_entry(
            db,
            data.date,
            f"Bill payment to {vendor.name}",
            journal_lines,
            source_type="bill_payment",
            source_id=payment.id,
        )
        payment.transaction_id = txn.id

    db.flush()
    # and the journal lines it settles (#1288): nothing more posts
    ledger_applications.apply(db, payment, data.ledger_applications)
    db.refresh(payment)
    # a Sub paid without an unconditional waiver on file: its other open
    # bills on the job wait for it, in a company that lets SlowBooks Pro
    # hold bills (#1569)
    program_holds.place_for_vendors(db, [vendor.id])
    resp = _validated(db, payment)
    resp.vendor_name = vendor.name
    resp.discounts = _discounts(db, payment)
    request_keys.finish(db, replay, 201, resp.model_dump(mode="json"), response)
    db.commit()
    return resp


@router.post("/{bill_payment_id}/discount", response_model=BillPaymentResponse)
def add_discount(
    bill_payment_id: int = Path(ge=1, le=BIGINT_MAX),
    data: BillPaymentDiscountAdd = ...,
    request: Request = None,
    response: Response = None,
    db: Session = Depends(get_db),
):
    """Take an early-payment discount with a bill payment already recorded
    (#665), checked against the bill's terms on the payment's date and its
    balance before the payment, posted as one taken with it would be.
    Claimed before anything is read, and an Idempotency-Key honoured, as
    the customer side (#665)."""
    from app.routes._roles import is_admin
    from app.routes.payments import _claim
    from app.services import early_pay_discounts
    from app.services.currency import document_currency, home_currency

    # a query parameter this route doesn't take is refused, not ignored
    if request is not None and request.query_params:
        key = next(iter(request.query_params.keys()))
        raise HTTPException(
            status_code=422, detail=said("'{}' is not a parameter this accepts.", key)
        )
    replay = request_keys.reserve(
        db,
        request,
        f"POST /api/bill-payments/{bill_payment_id}/discount",
        data.model_dump(),
        _actor(db),
    )
    if replay is not None and not isinstance(replay, request_keys.Reservation):
        return replay
    _claim(db, BillPayment, bill_payment_id)
    payment = (
        db.query(BillPayment)
        .filter(BillPayment.id == bill_payment_id)
        .with_for_update()
        .first()
    )
    if not payment:
        raise HTTPException(status_code=404, detail="Bill payment not found")
    if payment.is_voided:
        raise HTTPException(
            status_code=400, detail="This payment is void, so no discount goes with it."
        )
    check_closing_date(db, payment.date)
    # A discount of zero or less can't be taken; say so before the account
    # check, which otherwise advised leaving out the required account (#665).
    if _q(data.discount) <= 0:
        raise HTTPException(
            status_code=400, detail="A discount must be more than zero."
        )
    acct = early_pay_discounts.discount_account(
        db, data.discount_account_id, [data.discount], data.allow_discount_override
    )
    bill = db.query(Bill).filter(Bill.id == data.bill_id).with_for_update().first()
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")
    # a discount settles the bill as a payment does: not while it is held
    refuse_if_held(bill)
    number = bill.bill_number
    paid = next((a for a in payment.allocations if a.bill_id == bill.id), None)
    if paid is None:
        raise HTTPException(
            status_code=400,
            detail=(
                f"This payment paid nothing on bill {number}; a discount is taken "
                "with the payment that paid it."
            ),
        )
    # No void-bill guard here: a bill with a payment that paid it has
    # amount_paid > 0, which void_bill refuses, and a void payment is refused
    # above, so a void bill is unreachable (#665, pass 5: dead code removed).
    discount = _q(data.discount)
    if discount > Decimal(str(bill.balance_due)):
        raise HTTPException(
            status_code=400,
            detail=(
                f"A ${discount:,.2f} discount is more than the "
                f"${Decimal(str(bill.balance_due)):,.2f} still due on bill {number}."
            ),
        )
    early_pay_discounts.refuse_foreign(
        bill, document_currency(bill, db), home_currency(db), number, "bill"
    )
    against = early_pay_discounts.check_against_terms(
        db,
        bill,
        "bill",
        number,
        discount,
        bill.total,
        payment.date,
        data.allow_discount_override,
        request is None or is_admin(request),
    )
    early_pay_discounts.post_vendor_discount(db, payment, bill, discount, acct, against)
    early_pay_discounts.record_override(
        payment, [against] if against else [], _actor(db)
    )
    db.flush()
    db.refresh(payment)
    resp = _validated(db, payment)
    resp.vendor_name = payment.vendor.name if payment.vendor else None
    resp.discounts = _discounts(db, payment)
    request_keys.finish(db, replay, 200, resp.model_dump(mode="json"), response)
    db.commit()
    return resp


@router.put("/{bill_payment_id}/memo", response_model=BillPaymentResponse)
def update_bill_payment_memo(
    bill_payment_id: int, data: BillPaymentMemoUpdate, db: Session = Depends(get_db)
):
    """Set the payment's memo, which prints on its check's memo line (#602).
    Print Check saves the memo here first. Nothing is posted: the memo is
    not in the books, so a closed period does not refuse it."""
    payment = db.query(BillPayment).filter(BillPayment.id == bill_payment_id).first()
    if not payment:
        raise HTTPException(status_code=404, detail="Bill payment not found")
    if payment.is_voided:
        raise HTTPException(status_code=400, detail="A void payment has no check.")
    payment.notes = (data.notes or "").strip() or None
    db.commit()
    db.refresh(payment)
    resp = _validated(db, payment)
    if payment.vendor:
        resp.vendor_name = payment.vendor.name
    return resp


@router.put("/{bill_payment_id}/number", response_model=BillPaymentResponse)
def update_bill_payment_number(
    bill_payment_id: int,
    data: BillPaymentNumberUpdate,
    db: Session = Depends(get_db),
    allow_duplicate_check_number: bool = Query(False),
):
    """Change the payment's check number or reference in place: "EFT" on a
    payment made online, or the number of the check that was written. The
    number is not in the books (the posting carries none), so the payment
    is not voided and replaced, and a closed period does not refuse it. A
    number the paying account already has is asked about as Pay Bills
    asks (#481); several payments may share a reference such as "EFT",
    which is not a check number."""
    payment = db.query(BillPayment).filter(BillPayment.id == bill_payment_id).first()
    if not payment:
        raise HTTPException(status_code=404, detail="Bill payment not found")
    if payment.is_voided:
        raise HTTPException(
            status_code=400,
            detail="This bill payment is void; there is nothing to change.",
        )
    number = (data.check_number or "").strip() or None
    if number and number != (payment.check_number or "").strip():
        bank_id = payment.pay_from_account_id or get_checking_account_id(db)
        refuse_duplicate(
            db,
            bank_id,
            number,
            allow=allow_duplicate_check_number,
            exclude_bill_payment_id=payment.id,
        )
    renumbered = number != ((payment.check_number or "").strip() or None)
    payment.check_number = number
    # the number of the check that was written (#1911), as a new check's
    if number and renumbered and _by_check(payment):
        check_written(
            db, payment.pay_from_account_id or get_checking_account_id(db), number
        )
    db.commit()
    db.refresh(payment)
    resp = _validated(db, payment)
    if payment.vendor:
        resp.vendor_name = payment.vendor.name
    return resp


@router.post("/{bill_payment_id}/void", response_model=BillPaymentResponse)
def void_bill_payment(bill_payment_id: int, db: Session = Depends(get_db)):
    """Void a bill payment — reverses JE and restores bill balances.

    Mirror of /api/payments/{id}/void for the AP side. Posts a reversing
    journal entry dated to the original payment, walks each allocation,
    and restores the bill's amount_paid / balance_due / status to its
    pre-payment values. The journal lines it settled (#1288) open again with
    it: an application counts while its payment stands.
    """
    # Row-lock the payment so two concurrent voids can't both pass the
    # is_voided guard and post duplicate reversing JEs.
    payment = (
        db.query(BillPayment)
        .filter(BillPayment.id == bill_payment_id)
        .with_for_update()
        .first()
    )
    if not payment:
        raise HTTPException(status_code=404, detail="Bill payment not found")
    if payment.is_voided:
        raise HTTPException(status_code=400, detail="Bill payment already voided")
    check_closing_date(db, payment.date)
    # The bill's view offers Void on each payment now. A check that cleared
    # in a completed reconciliation stays put, as every other void refuses.
    if payment.transaction is not None:
        from app.services.bank_posting import assert_not_reconciled

        assert_not_reconciled(payment.transaction)

    if payment.transaction_id:
        # every line, the cash-basis ones included, each undone on its
        # own basis (#483)
        original_lines = all_lines(db, payment.transaction_id)
        reverse_lines = [
            {
                "account_id": ol.account_id,
                "debit": ol.credit,
                "credit": ol.debit,
                "description": void_line_memo(ol.description),
                "class_id": ol.class_id,
                "job_id": ol.job_id,
                "customer_id": ol.customer_id,
                "cost_code_id": ol.cost_code_id,
                "cost_type": ol.cost_type,
                "function": ol.function,
                "basis": ol.basis,
            }
            for ol in original_lines
        ]
        if reverse_lines:
            vendor = db.query(Vendor).filter(Vendor.id == payment.vendor_id).first()
            vname = vendor.name if vendor else "Unknown"
            create_journal_entry(
                db,
                payment.date,
                f"VOID Bill payment to {vname}",
                reverse_lines,
                source_type="bill_payment_void",
                source_id=payment.id,
            )
        if payment.transaction is not None:
            from app.services.bank_posting import release_statement_links

            # A statement line matched to this check goes back to review.
            release_statement_links(db, payment.transaction)

    # A bill payment the QuickBooks Online import carried onto 2000 with no
    # posting (an unapplied one, or a carried bill's paid part): its amount
    # comes back onto 2000 from QuickBooks' payable, so the A/P aging still
    # equals 2000 (#713)
    from app.services.qbo_export_import import void_carried_payable_posting

    void_carried_payable_posting(db, payment=payment)

    # The discounts taken with it go first (#664), then its own amounts.
    from app.services.early_pay_discounts import void_vendor_discounts

    void_vendor_discounts(db, payment)

    # The bills it paid are owed again. Each is locked first, so a payment
    # being entered on one at the same moment waits and reads what this left.
    bills = [
        bill
        for alloc in payment.allocations
        if (
            bill := db.query(Bill)
            .filter(Bill.id == alloc.bill_id)
            .with_for_update()
            .first()
        )
    ]
    payment.is_voided = True
    settled(db, *bills)
    db.commit()
    db.refresh(payment)
    resp = _validated(db, payment)
    if payment.vendor:
        resp.vendor_name = payment.vendor.name
    return resp


@router.post("/{bill_payment_id}/replace", response_model=BillPaymentResponse)
def replace_bill_payment(
    bill_payment_id: int,
    data: BillPaymentCreate,
    db: Session = Depends(get_db),
    allow_duplicate_check_number: bool = Query(False),
):
    """Change a bill payment (#689): void it (its discounts with it, its
    bills given back their balances) and post `data` in its place, the two
    linked, under the void's refusals: a closed period, a reconciled check."""
    from app.services.replace_transaction import replace

    return replace(
        db, "bill_payment", bill_payment_id, data, allow_duplicate_check_number
    )
