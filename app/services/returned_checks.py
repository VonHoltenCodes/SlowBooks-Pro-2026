"""A customer's payment the bank sent back (#1841): a returned check.

The payment was received, and usually deposited, and stays as it was: the
deposit is on the bank statement at its whole amount. The return is its own
entry on the day the bank took the money back:

    DR  Accounts Receivable   what the payment took off it, owed again
    CR  the bank account      the payment's amount
    DR  bank fee expense      \\ what the bank charged for it, when it did
    CR  the bank account      /

and the payment's cash-basis lines (#483) come out on the same day, as a void
takes them out: the income counted when the money came in, and the Unapplied
Cash Payment Income of a part not on an invoice. They keep the invoice each
one recognized, so the cash-basis sales reports see the sale go back out.

The payment's allocations stay, as the history of what it paid; the invoices'
balances no longer count them. The entry is the return (`source_id` is the
payment) and stands until a void entry points at it, as a refund's does.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.accounts import Account, AccountType
from app.models.invoices import Invoice, InvoiceStatus
from app.models.items import Item, ItemType
from app.models.payments import Payment
from app.models.transactions import BASIS_BOTH, BASIS_CASH, Transaction
from app.services import cash_basis, customer_refunds
from app.services.accounting import (
    _q,
    all_lines,
    create_journal_entry,
    reversing_lines,
)
from app.services.closing_date import check_closing_date

ZERO = Decimal("0")

PAYMENT_RETURN = "payment_return"
PAYMENT_RETURN_VOID = "payment_return_void"
# the return's entry names the invoice made for the customer's fee
_FEE_INVOICE = "fee-invoice:"
FEE_ITEM = "Returned check fee"


@dataclass(frozen=True)
class ReturnedCheck:
    """A payment's standing return."""

    id: int  # its entry
    payment_id: int
    date: date
    amount: Decimal
    account_id: int
    account_name: str
    bank_fee: Decimal
    fee_invoice_id: Optional[int]
    fee_invoice_number: Optional[str]


def returned_ids():
    """A select of the payments a standing return took back, for a query to
    leave out: `Payment.id.notin_(returned_ids())`."""
    return select(Transaction.source_id).where(
        *customer_refunds.standing(PAYMENT_RETURN, PAYMENT_RETURN_VOID),
        Transaction.source_id.isnot(None),
    )


def return_dates(db: Session) -> dict[int, date]:
    """{payment id: the day the bank took it back}, every standing return."""
    return dict(
        db.query(Transaction.source_id, Transaction.date).filter(
            *customer_refunds.standing(PAYMENT_RETURN, PAYMENT_RETURN_VOID)
        )
    )


def live_returns(
    db: Session, payment_ids: Optional[Iterable[int]] = None
) -> dict[int, ReturnedCheck]:
    q = db.query(Transaction).filter(
        *customer_refunds.standing(PAYMENT_RETURN, PAYMENT_RETURN_VOID)
    )
    if payment_ids is not None:
        ids = sorted({int(i) for i in payment_ids})
        if not ids:
            return {}
        q = q.filter(Transaction.source_id.in_(ids))
    out = {}
    for txn in q:
        # the bank's lines are credits; the only other debit beside Accounts
        # Receivable's is the bank fee's expense
        banked = [ln for ln in txn.lines if ln.credit > 0 and ln.basis == BASIS_BOTH]
        fee = sum(
            (
                Decimal(str(ln.debit))
                for ln in txn.lines
                if ln.debit > 0
                and ln.basis == BASIS_BOTH
                and ln.account.account_type == AccountType.EXPENSE
            ),
            ZERO,
        )
        invoice = _fee_invoice(db, txn)
        out[txn.source_id] = ReturnedCheck(
            id=txn.id,
            payment_id=txn.source_id,
            date=txn.date,
            amount=_q(sum((Decimal(str(ln.credit)) for ln in banked), ZERO) - fee),
            account_id=banked[0].account_id,
            account_name=banked[0].account.name,
            bank_fee=_q(fee),
            fee_invoice_id=invoice.id if invoice else None,
            fee_invoice_number=invoice.invoice_number if invoice else None,
        )
    return out


def live_return(db: Session, payment_id: int) -> Optional[ReturnedCheck]:
    return live_returns(db, [payment_id]).get(payment_id)


def is_returned(db: Session, payment_id: int) -> bool:
    return live_return(db, payment_id) is not None


def refuse_if_returned(db: Session, payment_id: int, doing: str) -> None:
    found = live_return(db, payment_id)
    if found is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"The bank returned this payment on {found.date.isoformat()}, so it "
                f"can't be {doing}. If the return was a mistake, void the return "
                "first."
            ),
        )


def refuse_deposit_change(
    db: Session, lines, doing: str, new_date: Optional[date] = None
) -> None:
    """A deposit keeps the payments the bank has since returned: the return
    took the money out of the account that deposit put it in. `new_date`
    refuses only a deposit moved past the return."""
    ids = {
        ln.transaction.source_id
        for ln in lines
        if ln.transaction is not None and ln.transaction.source_type == "payment"
    }
    for found in live_returns(db, ids).values():
        if new_date is not None and new_date <= found.date:
            continue
        raise HTTPException(
            status_code=409,
            detail=(
                f"This deposit holds a ${found.amount:,.2f} payment the bank "
                f"returned on {found.date.isoformat()}, so {doing}. Void the "
                "return on that payment first."
            ),
        )


def _fee_invoice(db: Session, txn: Transaction) -> Optional[Invoice]:
    ref = txn.source_ref or ""
    if not ref.startswith(_FEE_INVOICE):
        return None
    return db.get(Invoice, int(ref[len(_FEE_INVOICE) :]))


def _bank_account(
    db: Session, payment: Payment, chosen_id: Optional[int], return_date: date
) -> Account:
    """The bank account the payment's money went into, which the return takes
    it out of: the payment's own, or its deposit's."""
    from app.services.undeposited_funds import (
        _where_is,
        deposit_bank_line,
        uf_account_id,
    )

    txn = db.get(Transaction, payment.transaction_id)
    uf_id = uf_account_id(db)
    kind, deposit = _where_is(db, payment)
    account = None
    if kind == "deposit":
        line = deposit_bank_line(deposit)
        account = line.account if line else None
        if return_date < deposit.date:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"This payment was deposited on {deposit.date.isoformat()}; the "
                    "bank can't have returned it before that."
                ),
            )
    elif kind == "deposited":
        # a deposit that didn't name its payments (an import's, or one typed
        # as an amount): only the person knows which account it went to
        if chosen_id is None:
            raise HTTPException(
                status_code=400,
                detail=(
                    "This payment was deposited, but the deposit doesn't say which "
                    "payments it held. Choose the bank account it went into."
                ),
            )
        account = db.get(Account, chosen_id)
        if account is None:
            raise HTTPException(status_code=404, detail="Account not found")
    elif any(uf_id and ln.account_id == uf_id and ln.debit > 0 for ln in txn.lines):
        raise HTTPException(
            status_code=400,
            detail=(
                "This payment is still in Undeposited Funds: it never reached the "
                "bank, so the bank can't return it. Void the payment instead."
            ),
        )
    else:
        account = next(
            (
                ln.account
                for ln in txn.lines
                if ln.debit > 0 and ln.account.bank_kind == "bank"
            ),
            None,
        )
    if account is None or account.bank_kind != "bank":
        raise HTTPException(
            status_code=400,
            detail=(
                "This payment did not go into a bank account, so there is no bank "
                "to return it."
            ),
        )
    if chosen_id is not None and chosen_id != account.id:
        raise HTTPException(
            status_code=400,
            detail=f"This payment went into {account.name}; the return comes out of it.",
        )
    return account


def _taken_back(db: Session, payment: Payment) -> list[dict]:
    """The payment's entry reversed, its bank side aside: what it took off
    Accounts Receivable, and its cash-basis lines with the invoice each one
    recognized. A processing fee kept out of it (#1689) stays spent."""
    out = []
    for line in all_lines(db, payment.transaction_id):
        if line.basis != BASIS_CASH and line.debit > 0:
            continue  # the money, or the processing fee
        (back,) = reversing_lines([line])
        if line.recognizes_invoice_id is not None:
            back["recognizes_invoice_id"] = line.recognizes_invoice_id
        out.append(back)
    owed = sum((back["debit"] for back in out if back["basis"] != BASIS_CASH), ZERO)
    if _q(owed) != _q(payment.amount):
        # not the entry a payment posts: don't guess at the difference
        raise HTTPException(
            status_code=400,
            detail=(
                "This payment's journal entry doesn't add up to the payment, so its "
                "return can't be posted from it. Record it with a journal entry."
            ),
        )
    return out


def _fee_item(db: Session, account_id: int) -> Item:
    """The service item the customer's fee is billed on when an income account
    was picked: an invoice line posts where its item says, so the fee stays on
    that account when the invoice is edited."""
    account = db.get(Account, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if account.account_type != AccountType.INCOME:
        raise HTTPException(
            status_code=400,
            detail=f"{account.name} is not an income account. Choose one for the fee.",
        )
    if not account.is_active:
        raise HTTPException(
            status_code=400,
            detail=f"{account.name} is inactive. Make it active in the chart first.",
        )
    named = (
        db.query(Item)
        .filter(Item.name.in_([FEE_ITEM, f"{FEE_ITEM} ({account.name})"[:200]]))
        .order_by(Item.id)
        .all()
    )
    for item in named:
        if item.income_account_id == account.id and item.is_active:
            return item
    item = Item(
        name=f"{FEE_ITEM} ({account.name})"[:200] if named else FEE_ITEM,
        item_type=ItemType.SERVICE,
        rate=ZERO,
        income_account_id=account.id,
        is_taxable=False,
    )
    db.add(item)
    db.flush()
    return item


def _bill_customer_fee(db: Session, payment: Payment, data) -> Optional[int]:
    """The invoice for the fee charged to the customer; None for no fee."""
    from app.routes.invoices.crud import post_invoice
    from app.schemas.invoices import InvoiceCreate
    from app.services.replace_transaction import _one_commit

    fee = _q(data.customer_fee or 0)
    if fee <= 0:
        if data.customer_fee_account_id is not None:
            raise HTTPException(
                status_code=400, detail="Enter the fee to charge the customer."
            )
        return None
    item = (
        _fee_item(db, data.customer_fee_account_id)
        if data.customer_fee_account_id is not None
        else None
    )
    what = f"Returned check fee, payment of {payment.date.isoformat()}"
    if payment.check_number:
        what += f" (check {payment.check_number})"
    line = {"description": what, "quantity": 1, "rate": fee, "is_taxable": False}
    if item is not None:
        line["item_id"] = item.id
    invoice = InvoiceCreate(
        customer_id=payment.customer_id,
        date=data.date,
        tax_rate=0,
        class_id=payment.class_id,
        lines=[line],
        # the bank has already sent the check back: a limit doesn't undo it
        allow_over_credit_limit=True,
        **({"terms": payment.customer.terms} if payment.customer.terms else {}),
    )
    with _one_commit(db):
        return post_invoice(invoice, db).id


def _set_balance(invoice: Invoice, amount: Decimal) -> None:
    """Move `amount` from paid to due (a return), or back (negative)."""
    invoice.amount_paid = _q(invoice.amount_paid or 0) - amount
    invoice.balance_due = _q(invoice.balance_due or 0) + amount
    if invoice.balance_due <= 0:
        invoice.status = InvoiceStatus.PAID
    elif invoice.amount_paid > 0:
        invoice.status = InvoiceStatus.PARTIAL
    else:
        invoice.status = InvoiceStatus.SENT


def _applied(db: Session, payment: Payment) -> list[tuple[Invoice, Decimal]]:
    """The invoices the payment paid, each held for this request, and how
    much of each."""
    by_invoice: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for a in payment.allocations:
        by_invoice[a.invoice_id] += Decimal(str(a.amount))
    held = {
        inv.id: inv
        for inv in db.query(Invoice)
        .filter(Invoice.id.in_(sorted(by_invoice)))
        .order_by(Invoice.id)
        .with_for_update()
    }
    return [(held[i], amount) for i, amount in by_invoice.items() if i in held]


def post_return(db: Session, payment_id: int, data) -> Transaction:
    """Record that the bank returned a payment: `data` is a
    PaymentReturnCreate. Flushed, not committed."""
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found")
    # The invoice goes first: numbering one starts over (a rollback) when
    # another request takes its number, and must find nothing of ours to lose.
    fee_invoice_id = _bill_customer_fee(db, payment, data)

    payment = customer_refunds._locked(db, customer_refunds.PAYMENT_REFUND, payment_id)
    if payment.is_voided:
        raise HTTPException(
            status_code=400, detail="This payment is void, so it can't be returned."
        )
    refuse_if_returned(db, payment.id, "returned again")
    customer_refunds.refuse_if_refunded(
        db, customer_refunds.PAYMENT_REFUND, payment.id, "marked returned"
    )
    customer_refunds.refuse_foreign(db, payment, "returned")
    if payment.transaction_id is None:
        raise HTTPException(
            status_code=400,
            detail=(
                "This payment came in with an import and has no entry of its own, "
                "so its return can't be posted from it. Record it with a journal "
                "entry."
            ),
        )
    if data.date < payment.date:
        raise HTTPException(
            status_code=400,
            detail=(
                f"The payment is dated {payment.date.isoformat()}; the bank can't "
                "have returned it before that."
            ),
        )
    check_closing_date(db, data.date)
    bank = _bank_account(db, payment, data.bank_account_id, data.date)

    payer = payment.customer.name if payment.customer else "customer"
    memo = "Returned check"
    if payment.check_number:
        memo += f" {payment.check_number}"
    memo += f" from {payer}"
    # The check number is the customer's, so it is in the words and not the
    # entry's reference, where it would read as a check of ours.
    lines = [{**back, "description": memo} for back in _taken_back(db, payment)]
    lines.append(
        {
            "account_id": bank.id,
            "debit": ZERO,
            "credit": _q(payment.amount),
            "description": memo,
            "class_id": payment.class_id,
        }
    )
    lines += _bank_fee_lines(db, data, bank, payment, memo)
    txn = create_journal_entry(
        db,
        data.date,
        memo,
        lines,
        source_type=PAYMENT_RETURN,
        source_id=payment.id,
        source_ref=f"{_FEE_INVOICE}{fee_invoice_id}" if fee_invoice_id else None,
    )
    for invoice, amount in _applied(db, payment):
        _set_balance(invoice, amount)
    db.flush()
    return txn


def _bank_fee_lines(db: Session, data, bank, payment, memo: str) -> list[dict]:
    fee = _q(data.bank_fee or 0)
    if fee <= 0:
        if data.bank_fee_account_id is not None:
            raise HTTPException(status_code=400, detail="Enter the bank's fee.")
        return []
    if data.bank_fee_account_id is None:
        raise HTTPException(
            status_code=400, detail="Choose the expense account for the bank's fee."
        )
    account = db.get(Account, data.bank_fee_account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if account.account_type != AccountType.EXPENSE:
        raise HTTPException(
            status_code=400,
            detail=(
                f"{account.name} is not an expense account. Choose one for the "
                "bank's fee."
            ),
        )
    if not account.is_active:
        raise HTTPException(
            status_code=400,
            detail=f"{account.name} is inactive. Make it active in the chart first.",
        )
    what = f"Bank fee: {memo}"
    side = {"description": what, "class_id": payment.class_id}
    return [
        {**side, "account_id": account.id, "debit": fee, "credit": ZERO},
        # a line of its own: the bank lists its fee apart from the check
        {**side, "account_id": bank.id, "debit": ZERO, "credit": fee},
    ]


def void_return(db: Session, payment_id: int) -> Optional[str]:
    """The return was a mistake: reverse its entry on its own date and pay
    the invoices again. Returns what the person should know about the fee
    invoice, if anything. Flushed, not committed."""
    from app.routes.invoices.lifecycle import void_invoice_unchecked
    from app.services.bank_posting import assert_not_reconciled, release_statement_links

    payment = customer_refunds._locked(db, customer_refunds.PAYMENT_REFUND, payment_id)
    found = live_return(db, payment.id)
    if found is None:
        raise HTTPException(
            status_code=400, detail="This payment has no return to void."
        )
    txn = db.get(Transaction, found.id)
    assert_not_reconciled(txn)
    check_closing_date(db, txn.date)
    applied = _applied(db, payment)
    for invoice, amount in applied:
        if invoice.status == InvoiceStatus.VOID:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Invoice {invoice.invoice_number}, which this payment paid, has "
                    "been voided since, so the payment can't go back on it."
                ),
            )
        if _q(invoice.balance_due) < amount:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Invoice {invoice.invoice_number} has ${invoice.balance_due:,.2f} "
                    f"due, less than the ${amount:,.2f} this payment paid on it. Void "
                    "what was paid on it since first."
                ),
            )
    create_journal_entry(
        db,
        txn.date,
        f"VOID {txn.description or ''}".strip(),
        reversing_lines(all_lines(db, txn.id)),
        source_type=PAYMENT_RETURN_VOID,
        source_id=txn.id,
    )
    release_statement_links(db, txn)
    for invoice, amount in applied:
        _set_balance(invoice, -amount)
    db.flush()
    # The invoices may have been edited while the payment was off them, when
    # its cash-basis lines were not rewritten as a paid invoice's are.
    for invoice, _amount in applied:
        cash_basis.recompute_invoice_cash_lines(db, invoice)
    fee = _fee_invoice(db, txn)
    if fee is None or fee.status == InvoiceStatus.VOID:
        return None
    if (fee.amount_paid or 0) > 0:
        return (
            f"Invoice {fee.invoice_number} for the returned check fee has money "
            "applied to it, so it was left as it is."
        )
    void_invoice_unchecked(fee.id, db, commit=False)
    return f"Invoice {fee.invoice_number} for the returned check fee was voided."
