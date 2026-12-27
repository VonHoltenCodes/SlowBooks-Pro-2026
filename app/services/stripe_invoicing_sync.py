"""What Stripe says of an invoice it sent, read back into the books (#1692).

Asked for by the invoice's id: on the hour while the app runs, on Check Stripe,
and when a webhook names it. A webhook's own words are never taken for it.

Everything recorded is keyed on Stripe's own id (the invoice payment, the
refund, the credit note), so reading the same thing twice records it once:

* a payment is a payment like any other, into Stripe clearing with the fee
  Stripe took;
* a refund is a credit memo and the refund of it out of Stripe clearing, with
  the sales tax in proportion, which is how Stripe Tax takes it off;
* a credit note is a credit memo with the tax Stripe gave back, applied to
  what was still owed, and any refund with it as above;
* void there is void here, and uncollectible there is written off here.

What cannot be recorded without a guess is said in a notice instead.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.models.credit_memos import (
    CreditApplication,
    CreditMemo,
    CreditMemoLine,
    CreditMemoStatus,
)
from app.models.invoices import Invoice, InvoiceStatus
from app.models.payments import Payment
from app.models.stripe_invoices import (
    IN_THE_BOOKS,
    MISMATCH,
    SENDING,
    UNKNOWN,
    VOID,
    StripeInvoice,
    StripeInvoiceCredit,
)
from app.services import stripe_invoicing as si
from app.services.accounting import (
    _q,
    create_journal_entry,
    get_ar_account_id,
    get_default_income_account_id,
    get_sales_tax_account_id,
)
from app.services.closing_date import get_closing_date
from app.services.payments.clearing import clearing_account_id, fee_account_id
from app.services.payments.recorder import record_provider_payment
from app.services.payments.stripe_api import StripeApi, StripeProblem, scrubbed
from app.services.stored_figures import settled

logger = logging.getLogger(__name__)

ZERO = Decimal("0")
# A paid invoice can still be refunded; it is asked about this long.
FOLLOWED = timedelta(days=120)
# the most invoices one round asks Stripe about
ROUND = 50


def _open_day(db: Session, seconds) -> date:
    day = si.day_of(seconds) if seconds else date.today()
    closing = get_closing_date(db)
    return date.today() if closing is not None and day <= closing else day


def _stops_a_round(exc: StripeProblem) -> bool:
    """Stripe is not answering, or not to this key: it will not for the next
    invoice either."""
    return not exc.answered or exc.status in (401, 429) or exc.status >= 500


def check(db: Session, invoice, trouble: Optional[list] = None) -> StripeInvoice:
    """Ask Stripe about one invoice and record what is new. A problem with
    Stripe ends as a notice, never as an error; `trouble` is given it too."""
    row = si.row_for(db, invoice.id)
    if row is None or row.state == si.NOT_SENT:
        raise HTTPException(
            status_code=409, detail="This invoice was not sent through Stripe."
        )
    api = si.connection_for(db, row)
    if row.state in (SENDING, UNKNOWN, MISMATCH):
        return _check_unfinished(db, api, row, invoice, trouble)
    notices: list[str] = []
    try:
        _check_final(db, api, row, invoice, notices)
    except StripeProblem as exc:
        db.rollback()
        if trouble is not None:
            trouble.append(exc)
        notices.append(f"Stripe could not be asked about everything. {exc.sentence}")
    except (IntegrityError, OperationalError):
        # another check recorded the same thing first; the unique ids held
        db.rollback()
        notices.append("Another check was saving at the same time. Check again.")
    row.notices = json.dumps(notices) if notices else None
    row.checked_at = datetime.now()
    db.commit()
    return row


def _check_unfinished(db: Session, api, row, invoice, trouble) -> StripeInvoice:
    """See what became of a send whose answer was lost. It never sends."""
    if row.state == SENDING and row.claimed_at > datetime.now() - si.STALE:
        return row
    row = si._claim(db, invoice, api, si.UNFINISHED)
    try:
        at_stripe = si.find_at_stripe(api, row)
        status = at_stripe.get("status") if at_stripe else None
        if status in ("open", "paid", "uncollectible"):
            row.stripe_invoice_id = at_stripe["id"]
            if si.settle_final(db, api, row, invoice, at_stripe):
                row.problem = (
                    "The invoice is final at Stripe and recorded here. Press Send "
                    "through Stripe to have Stripe email it."
                )
                db.commit()
            return row
        if status == "draft":
            row.stripe_invoice_id = at_stripe["id"]
            si._delete_draft(db, api, row)
    except StripeProblem as exc:
        if trouble is not None:
            trouble.append(exc)
        si._lost(db, row, exc)
        return row
    si.back_to_not_sent(
        db, row, invoice, "The last try did not reach the customer. Send it again."
    )
    return row


def _check_final(db: Session, api: StripeApi, row, invoice, notices: list[str]):
    at_stripe = si.read_invoice(api, row.stripe_invoice_id)
    si.note_status(row, at_stripe)
    db.commit()
    if row.stripe_status == "void":
        _void_here(db, row, invoice, notices)
        return
    if invoice.status == InvoiceStatus.VOID:
        return
    charges = _payments(db, api, row, invoice, at_stripe, notices)
    noted = _credit_notes(db, api, row, invoice, notices)
    _refunds(db, api, row, invoice, charges, noted, notices)
    if row.stripe_status == "uncollectible":
        _write_off(db, row, invoice, notices)
    _paid_outside(db, row, invoice, at_stripe, notices)


# ── payments ─────────────────────────────────────────────────────────────────


def _payments(db, api, row, invoice, at_stripe, notices) -> list[tuple[str, str]]:
    """Record each payment Stripe took, and return what the refunds of the
    recorded ones are listed by: ("payment_intent" or "charge", id)."""
    found = []
    for paid in api.every("/v1/invoice_payments", invoice=row.stripe_invoice_id):
        by = paid.get("payment") or {}
        kind = by.get("type")
        source = by.get(kind) if kind in ("payment_intent", "charge") else None
        source = source.get("id") if isinstance(source, dict) else source
        if paid.get("status") == "open" and kind == "payment_intent":
            if at_stripe.get("status") == "open":
                _failed_payment(api, source, notices)
            continue
        if paid.get("status") != "paid" or not source:
            continue
        # asked of a recorded payment too: a dispute comes days after it
        charge = _charge(api, kind, source) or {}
        amount = si.dollars(paid.get("amount_paid"))
        if charge.get("disputed"):
            notices.append(
                f"The customer's bank disputed the payment of ${amount:,.2f}. "
                "Follow it in the Stripe Dashboard; what the dispute takes back "
                "is not recorded here."
            )
        if db.query(Payment.id).filter(Payment.reference == paid["id"]).first():
            found.append((kind, source))
            continue
        entry = charge.get("balance_transaction")
        if not isinstance(entry, dict):
            notices.append(
                "Stripe took a payment and has not said its fee yet. It is "
                "recorded at the next check."
            )
            continue
        if (entry.get("currency") or "usd") != "usd":
            notices.append(
                f"A payment of ${amount:,.2f} settled in another currency and was "
                "not recorded."
            )
            continue
        when = (paid.get("status_transitions") or {}).get("paid_at")
        result = record_provider_payment(
            db,
            "stripe",
            "Stripe",
            invoice.id,
            paid["id"],
            amount,
            fee=si.dollars(entry.get("fee")),
            when=si.day_of(when) if when else None,
            exact=True,
        )
        if result in ("over_balance", "invoice_already_settled"):
            db.rollback()
            notices.append(
                f"Stripe took a payment of ${amount:,.2f}, more than the "
                f"${invoice.balance_due:,.2f} owed here, so it was not recorded. "
                "If this invoice was written off or credited here, void that "
                "first, then press Check Stripe."
            )
            continue
        # another check may have recorded it first: its row lock is let go
        db.rollback()
        found.append((kind, source))
    db.refresh(invoice)
    return found


def _charge(api: StripeApi, kind: str, source: str) -> Optional[dict]:
    if kind == "charge":
        return api.get(f"/v1/charges/{source}", expand=["balance_transaction"])
    intent = api.get(
        f"/v1/payment_intents/{source}",
        expand=["latest_charge.balance_transaction"],
    )
    charge = intent.get("latest_charge")
    return charge if isinstance(charge, dict) else None


def _failed_payment(api: StripeApi, intent_id: str, notices: list[str]) -> None:
    error = api.get(f"/v1/payment_intents/{intent_id}").get("last_payment_error")
    if error:
        said = scrubbed(str(error.get("message") or "")).strip()[:200]
        notices.append(f"The customer's last try to pay failed. {said}".strip())


def _paid_outside(db, row, invoice, at_stripe, notices) -> None:
    """Paid there with money that did not come through Stripe: a person says
    where it went, with Receive Payment."""
    outside = si.dollars(at_stripe.get("amount_paid_off_stripe"))
    row.paid_outside = outside if outside > 0 else None
    owed = invoice.balance_due or ZERO
    if outside > 0 and owed > 0:
        notices.append(
            f"${outside:,.2f} of this invoice was marked paid outside Stripe. "
            "Enter that money here with Receive Payment."
        )


# ── void and uncollectible ───────────────────────────────────────────────────


def _void_here(db: Session, row, invoice, notices: list[str]) -> None:
    from app.routes.invoices.lifecycle import void_invoice_unchecked

    row.state = VOID
    db.commit()
    if invoice.status == InvoiceStatus.VOID:
        return
    try:
        void_invoice_unchecked(invoice.id, db)
    except HTTPException as exc:
        db.rollback()
        memos = _credit_memos_in_the_way(db, row)
        if memos:
            # what is applied is a credit note's memo, not a payment: say
            # which, so the person is not sent looking for a payment
            notices.append(
                "The invoice is void at Stripe and is still open here, because "
                f"{_listed(memos)} from a Stripe credit note is applied to it. "
                f"Void {'it' if len(memos) == 1 else 'them'}, then void the "
                "invoice."
            )
            return
        notices.append(
            f"The invoice is void at Stripe and could not be voided here. "
            f"{si._words(exc)}"
        )


def _credit_memos_in_the_way(db: Session, row) -> list[str]:
    """The numbers of the credit memos made from this invoice's credit
    notes that still stand."""
    ids = [
        c.credit_memo_id
        for c in db.query(StripeInvoiceCredit).filter(
            StripeInvoiceCredit.stripe_invoice_row_id == row.id,
            StripeInvoiceCredit.kind == "credit_note",
            StripeInvoiceCredit.credit_memo_id.isnot(None),
        )
    ]
    if not ids:
        return []
    return [
        m.memo_number
        for m in db.query(CreditMemo)
        .filter(CreditMemo.id.in_(ids), CreditMemo.status != CreditMemoStatus.VOID)
        .order_by(CreditMemo.id)
    ]


def _listed(numbers: list[str]) -> str:
    if len(numbers) == 1:
        return f"credit memo {numbers[0]}"
    return "credit memos " + ", ".join(numbers[:-1]) + " and " + numbers[-1]


def _write_off(db: Session, row, invoice, notices: list[str]) -> None:
    from app.routes.invoices.lifecycle import _post_write_off

    if row.write_off_memo_id is not None or (invoice.balance_due or ZERO) <= 0:
        return
    memo = _post_write_off(
        db,
        invoice,
        date.today(),
        _q(invoice.balance_due),
        f"Marked uncollectible at Stripe: invoice {row.stripe_number}",
    )
    row.write_off_memo_id = memo.id
    db.commit()


# ── credit notes and refunds ─────────────────────────────────────────────────


def _known(db: Session, external_id: str) -> Optional[StripeInvoiceCredit]:
    return db.query(StripeInvoiceCredit).filter_by(external_id=external_id).first()


def _note(
    db, row, kind: str, external_id: str, amount, memo, entry=None, taxable=None
) -> None:
    db.add(
        StripeInvoiceCredit(
            stripe_invoice_row_id=row.id,
            kind=kind,
            external_id=external_id,
            amount=amount,
            taxable=taxable,
            credit_memo_id=memo.id if memo else None,
            transaction_id=entry.id if entry else None,
        )
    )
    # its unique id stops a second reader here, before anything is committed
    db.flush()


def _credit_notes(db, api, row, invoice, notices) -> set[str]:
    """Record each credit note; return the refunds that belong to one."""
    refunds: set[str] = set()
    for note in _oldest_first(api, "/v1/credit_notes", invoice=row.stripe_invoice_id):
        parts = note.get("refunds") or []
        ids = {_id(p.get("refund")): p for p in parts if p.get("refund")}
        refunds |= set(ids)
        known = _known(db, note["id"])
        total = si.dollars(note.get("total"))
        if note.get("status") == "void":
            if known is not None:
                notices.append(
                    f"Credit note {note.get('number')} was voided at Stripe. Void "
                    "its credit memo here."
                )
            continue
        if known is None:
            if total <= 0:
                continue
            here = [k for k in (_known(db, refund_id) for refund_id in ids) if k]
            if here:
                # its refund came first, and is here with its share of the tax
                _say_what_differs(db, api, note, total, here, notices)
                continue
            day = _open_day(db, note.get("effective_at") or note.get("created"))
            if _by_amount(api, note):
                tax, taxed = _tax_share(db, row, invoice, total)
            else:
                tax = _tax_of(note, total)
                taxed = si.taxed_amount(api, "credit_notes", note)
            memo = _credit_memo(
                db,
                invoice,
                day,
                total - tax,
                tax,
                f"Stripe credit note {note.get('number')}",
            )
            _note(
                db,
                row,
                "credit_note",
                note["id"],
                total,
                memo,
                taxable=min(taxed, total - tax),
            )
            applied = min(
                si.dollars(note.get("pre_payment_amount")), invoice.balance_due or ZERO
            )
            if applied > 0:
                db.add(
                    CreditApplication(
                        credit_memo_id=memo.id, invoice_id=invoice.id, amount=applied
                    )
                )
                settled(db, memo, invoice)
            db.commit()
            known = _known(db, note["id"])
        for refund_id, part in ids.items():
            if _known(db, refund_id) is None:
                refund = api.get(
                    f"/v1/refunds/{refund_id}", expand=["balance_transaction"]
                )
                memo = db.get(CreditMemo, known.credit_memo_id)
                amount = si.dollars(part.get("amount_refunded"))
                _refund(db, row, refund, memo, amount, notices)
    return refunds


def _id(value) -> str:
    return value["id"] if isinstance(value, dict) else str(value)


def _oldest_first(api: StripeApi, path: str, **params) -> list[dict]:
    """A list Stripe gives newest first, in the order things happened."""
    found = list(api.every(path, **params))[::-1]
    return sorted(found, key=lambda x: x.get("created") or 0)


def _by_amount(api: StripeApi, note: dict) -> bool:
    """Whether a credit note is for an amount and not for lines. Stripe's answer
    shows no tax on one, and Stripe Tax divides it between the sale and the tax
    all the same (https://docs.stripe.com/tax/invoicing/refunds)."""
    return not list(api.every(f"/v1/credit_notes/{note['id']}/lines"))


def _tax_of(note: dict, total: Decimal) -> Decimal:
    before = note.get("total_excluding_tax")
    return ZERO if before is None else total - si.dollars(before)


def _say_what_differs(db, api, note: dict, total: Decimal, here: list, notices) -> None:
    """A credit note made for a refund that is in the books: one event, which
    Stripe Tax counts once too. Said only when its figures are not the same."""
    memos = [db.get(CreditMemo, k.credit_memo_id) for k in here]
    amount = sum((k.amount for k in here), ZERO)
    tax = sum((memo.tax_amount or ZERO for memo in memos if memo), ZERO)
    back = _tax_of(note, total)
    if total == amount and _by_amount(api, note):
        return
    if (total, back) != (amount, tax):
        notices.append(
            f"Credit note {note.get('number')} at Stripe is ${total:,.2f} with "
            f"${back:,.2f} of sales tax. The refund it was made for is recorded "
            f"here already, as ${amount:,.2f} with ${tax:,.2f} of sales tax. "
            "Enter the difference with a journal entry."
        )


def _tax_share(db, row, invoice, amount: Decimal) -> tuple[Decimal, Decimal]:
    """(the sales tax in a refund or credit note for an amount, the amount that
    tax was on): its share of what has not been given back yet, as Stripe Tax
    works it out (https://docs.stripe.com/tax/invoicing/refunds)."""
    total = invoice.total or ZERO
    tax, taxable = row.stripe_tax or ZERO, row.stripe_taxable or ZERO
    memos = {}
    for known in db.query(StripeInvoiceCredit).filter_by(stripe_invoice_row_id=row.id):
        taxable -= known.taxable or ZERO
        memos[known.credit_memo_id] = db.get(CreditMemo, known.credit_memo_id or 0)
    for memo in memos.values():
        if memo is not None:
            total -= memo.total or ZERO
            tax -= memo.tax_amount or ZERO
    if total <= 0 or tax <= 0:
        return ZERO, ZERO
    part = min(amount / total, Decimal(1))
    return _q(tax * part), _q(max(taxable, ZERO) * part)


def _refunds(db, api, row, invoice, charges, noted: set[str], notices) -> None:
    """Refunds made without a credit note."""
    for by, source in charges:
        for refund in _oldest_first(
            api, "/v1/refunds", **{by: source, "expand": ["data.balance_transaction"]}
        ):
            known = _known(db, refund["id"])
            if known is not None and refund.get("status") in ("failed", "canceled"):
                # Stripe Tax keeps a credit note whose refund failed, and takes
                # back the change it made for a refund that had none
                notices.append(
                    f"The refund of ${known.amount:,.2f} failed later at Stripe. "
                    + (
                        "Void the refund here. Its credit note stands, so the "
                        "customer still has that credit."
                        if refund["id"] in noted and known.taxable is None
                        else "Void its refund and its credit memo here."
                    )
                )
            if known is not None or refund["id"] in noted:
                continue
            if refund.get("status") != "succeeded":
                continue
            amount = si.dollars(refund.get("amount"))
            tax, taxable = _tax_share(db, row, invoice, amount)
            memo = _credit_memo(
                db,
                invoice,
                _open_day(db, refund.get("created")),
                amount - tax,
                tax,
                "Refunded at Stripe",
            )
            _refund(db, row, refund, memo, amount, notices, taxable)


def _refund(
    db, row, refund: dict, memo, amount: Decimal, notices, taxable=None
) -> None:
    """The money of one refund, out of Stripe clearing. `taxable` is what the
    tax given back was on, for a refund with no credit note of its own."""
    from app.schemas.customer_refunds import CreditRefundCreate
    from app.services.customer_refunds import CREDIT_MEMO_REFUND, post_refund

    if refund.get("status") != "succeeded":
        return
    day = max(_open_day(db, refund.get("created")), memo.date)
    clearing = clearing_account_id(db, "stripe")
    try:
        entry = post_refund(
            db,
            CREDIT_MEMO_REFUND,
            memo.id,
            CreditRefundCreate(
                date=day, amount=amount, account_id=clearing, reference=refund["id"]
            ),
            from_clearing=True,
        )
    except HTTPException as exc:
        db.rollback()
        notices.append(
            f"A refund of ${amount:,.2f} at Stripe was not recorded. {si._words(exc)}"
        )
        return
    _note(db, row, "refund", refund["id"], amount, memo, entry, taxable)
    moved = refund.get("balance_transaction")
    fee = si.dollars(moved.get("fee")) if isinstance(moved, dict) else ZERO
    if fee > 0:
        words = "Stripe's fee on a refund"
        create_journal_entry(
            db,
            day,
            words,
            [
                {
                    "account_id": fee_account_id(db, "stripe"),
                    "debit": fee,
                    "credit": ZERO,
                    "description": words,
                },
                {
                    "account_id": clearing,
                    "debit": ZERO,
                    "credit": fee,
                    "description": words,
                },
            ],
            source_type="manual",
            reference=refund["id"],
        )
    db.commit()


def _credit_memo(
    db: Session, invoice, day: date, before: Decimal, tax: Decimal, words: str
) -> CreditMemo:
    """A credit memo for `before` plus `tax`, over the invoice's own lines in
    proportion, so each income account gives back its share. The tax is
    Stripe's; no stock comes back with it. Flushed, not committed."""
    from app.services.numbering import next_credit_memo_number

    day = max(day, invoice.date)
    memo = CreditMemo(
        memo_number=next_credit_memo_number(db),
        customer_id=invoice.customer_id,
        date=day,
        original_invoice_id=invoice.id,
        subtotal=before,
        tax_rate=ZERO,
        tax_amount=tax,
        total=before + tax,
        notes=f"{words} on invoice {invoice.invoice_number}",
        class_id=invoice.class_id,
        job_id=invoice.job_id,
        status=CreditMemoStatus.ISSUED,
    )
    db.add(memo)
    db.flush()
    lines = [line for line in invoice.lines if (line.amount or 0) > 0]
    whole = sum((line.amount for line in lines), ZERO)
    entry_lines = []
    left = before
    for number, line in enumerate(lines):
        last = number == len(lines) - 1
        share = left if last else min(_q(before * line.amount / whole), left)
        left -= share
        if share <= 0:
            continue
        db.add(
            CreditMemoLine(
                credit_memo_id=memo.id,
                item_id=line.item_id,
                description=line.description,
                quantity=1,
                rate=share,
                amount=share,
                class_id=line.class_id,
                job_id=line.job_id,
                cost_code_id=line.cost_code_id,
                cost_type=line.cost_type,
                line_order=number,
            )
        )
        income = line.item.income_account_id if line.item else None
        entry_lines.append(
            {
                "account_id": income or get_default_income_account_id(db),
                "debit": share,
                "credit": ZERO,
                "description": line.description or "",
                "class_id": line.class_id,
                "job_id": line.job_id,
                "cost_code_id": line.cost_code_id,
                "cost_type": line.cost_type,
            }
        )
    if tax > 0:
        entry_lines.append(
            {
                "account_id": get_sales_tax_account_id(db),
                "debit": tax,
                "credit": ZERO,
                "description": "Sales tax credit",
            }
        )
    entry_lines.append(
        {
            "account_id": get_ar_account_id(db),
            "debit": ZERO,
            "credit": before + tax,
            "description": f"Credit Memo {memo.memo_number}",
        }
    )
    entry = create_journal_entry(
        db,
        day,
        f"Credit Memo {memo.memo_number} - {invoice.customer.name}",
        entry_lines,
        source_type="credit_memo",
        source_id=memo.id,
        class_id=memo.class_id,
        job_id=memo.job_id,
    )
    memo.transaction_id = entry.id
    settled(db, memo)
    return memo


# ── many at once ─────────────────────────────────────────────────────────────


def check_all(db: Session, limit: int = ROUND) -> dict:
    """Ask Stripe about every invoice that can still change, the one asked
    about longest ago first. A Stripe that does not answer, or refuses the key,
    ends the round. Returns {"checked", "problems"}."""
    since = datetime.now() - FOLLOWED
    rows = (
        db.query(StripeInvoice.invoice_id)
        .filter(
            or_(
                StripeInvoice.state.in_((SENDING, UNKNOWN)),
                StripeInvoice.state.in_(IN_THE_BOOKS)
                & or_(
                    StripeInvoice.stripe_status == "open",
                    StripeInvoice.started_at > since,
                ),
            )
        )
        .order_by(StripeInvoice.checked_at.is_not(None), StripeInvoice.checked_at)
        .limit(limit)
        .all()
    )
    done, problems = 0, []
    for (invoice_id,) in rows:
        invoice = db.get(Invoice, invoice_id)
        trouble: list[StripeProblem] = []
        try:
            row = check(db, invoice, trouble)
        except HTTPException as exc:
            db.rollback()
            problems.append({"invoice_id": invoice_id, "problem": si._words(exc)})
            continue
        except Exception:
            db.rollback()
            logger.exception("checking invoice %s with Stripe stopped", invoice_id)
            problems.append(
                {"invoice_id": invoice_id, "problem": "The check did not finish."}
            )
            continue
        done += 1
        for notice in json.loads(row.notices) if row.notices else []:
            problems.append({"invoice_id": invoice_id, "problem": notice})
        if any(_stops_a_round(exc) for exc in trouble):
            break
    return {"checked": done, "problems": problems}
