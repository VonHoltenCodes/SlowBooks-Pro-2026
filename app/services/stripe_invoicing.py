"""Send an invoice through Stripe Invoicing, with Stripe Tax (#1692).

The invoice is written here and sent by Stripe as Stripe's own. Stripe Tax
works the tax out, and the books take the final invoice's figures; no tax is
worked out here. docs/design/stripe-invoicing.md has the endpoints, the states
and what has not been seen against a real account.

The order of the steps is what keeps the two sides from disagreeing:

* The books' row says "sending" and is committed before Stripe is asked for
  anything, and every answer is committed before the next request.
* Stripe's invoice stays a draft that Stripe never sends by itself until its
  total before tax is the books' own. A draft can be deleted without a trace.
* Once it is final it is recorded here from Stripe's figures, and only then is
  Stripe told to email it.
* An answer that was lost leaves the row "unknown". The next look finds the
  invoice at Stripe by the key the row was made with, and goes on from there.

What comes back later (payments, refunds, voids) is stripe_invoicing_sync's.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Callable, Optional

from fastapi import HTTPException
from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.contacts import Customer
from app.models.invoices import InvoiceStatus
from app.models.items import ItemType
from app.models.stripe_invoices import (
    IN_THE_BOOKS,
    MISMATCH,
    NOT_SENT,
    RECORDED,
    SENDING,
    SENT,
    UNKNOWN,
    VOID,
    StripeInvoice,
)
from app.services.accounting import _q
from app.services.closing_date import get_closing_date
from app.services.payments.stripe_api import StripeApi, StripeProblem, is_live
from app.services.settings_service import get_setting_raw
from app.services.stored_figures import settled

logger = logging.getLogger(__name__)

ZERO = Decimal("0")

# Stripe's tax codes (https://docs.stripe.com/tax/tax-codes)
SERVICES = "txcd_20030000"  # General - Services
GOODS = "txcd_99999999"  # General - Tangible Goods
# Shipping, and Shipping and Handling: an invoice's shipping cost
SHIPPING_CODES = frozenset({"txcd_92010000", "txcd_92010001", "txcd_92010004"})
CODE_BY_TYPE = {
    ItemType.SERVICE: SERVICES,
    ItemType.LABOR: SERVICES,
    ItemType.PRODUCT: GOODS,
    ItemType.MATERIAL: GOODS,
}

# the most lines Stripe takes on an invoice, and the least it charges
MOST_LINES = 250
LEAST_TOTAL = Decimal("0.50")
# the longest a line's words, the invoice's description and its footer may be;
# Stripe refuses the request over them
MOST_WORDS = 500
MOST_FOOTER = 5000
# A request takes at most a minute, so a step begun longer ago than this has
# no one working on it.
STALE = timedelta(minutes=10)

SETUP = "Settings → Connections → Online Payments"


def cents(amount) -> int:
    return int(_q(Decimal(str(amount))) * 100)


def dollars(amount) -> Decimal:
    """Stripe's whole cents, exactly."""
    return _q(Decimal(int(amount or 0)) / 100)


def day_of(seconds) -> date:
    return datetime.fromtimestamp(int(seconds)).date()


# ── the company's setting ────────────────────────────────────────────────────


def turned_on(db: Session) -> bool:
    return get_setting_raw(db, "stripe_invoicing_enabled") == "true"


def key_mode(db: Session) -> Optional[str]:
    """ "live" or "test", or None with no key."""
    key = get_setting_raw(db, "stripe_invoicing_key") or ""
    return None if not key else "live" if is_live(key) else "test"


def connection(db: Session) -> StripeApi:
    """The company's connection. Asked of the key alone and not the switch:
    an invoice already at Stripe is still followed after it is turned off."""
    key = get_setting_raw(db, "stripe_invoicing_key") or ""
    if not key:
        raise HTTPException(
            status_code=409,
            detail=f"No Stripe restricted key is saved. Enter one under {SETUP}.",
        )
    return StripeApi(key)


def row_for(db: Session, invoice_id: int) -> Optional[StripeInvoice]:
    return db.query(StripeInvoice).filter_by(invoice_id=invoice_id).first()


def connection_for(db: Session, row: StripeInvoice) -> StripeApi:
    api = connection(db)
    if row.livemode != api.livemode:
        was, now = ("live", "test") if row.livemode else ("test", "live")
        raise HTTPException(
            status_code=409,
            detail=(
                f"This invoice was sent with a {was} key and the key saved now is "
                f"a {now} key, so Stripe can't be asked about it. Save a {was} "
                f"key under {SETUP}."
            ),
        )
    return api


# ── what an invoice at Stripe refuses here ───────────────────────────────────


def held(db: Session, invoice_id: int) -> Optional[StripeInvoice]:
    """The row of an invoice Stripe has, or may have; None for any other."""
    row = row_for(db, invoice_id)
    return row if row is not None and row.state != NOT_SENT else None


def refuse_if_held(db: Session, invoice, doing: str) -> None:
    """One sentence for everything that would make the two sides differ."""
    row = held(db, invoice.id)
    if row is None:
        return
    if row.state in (SENDING, UNKNOWN, MISMATCH):
        what = (
            "Sending it through Stripe is not finished. Open the invoice and "
            "finish or cancel that first."
        )
    else:
        what = (
            "Stripe sent it and holds the same figures. To correct it, void it "
            "(that voids it at Stripe too) and send a new invoice."
        )
    raise HTTPException(
        status_code=409,
        detail=f"Invoice {invoice.invoice_number} can't be {doing} here. {what}",
    )


def refuse_payment(db: Session, invoice) -> None:
    """Money for an invoice Stripe collects is read back from Stripe; entered
    here too, it would be counted twice. What Stripe itself says was paid some
    other way may be entered."""
    row = held(db, invoice.id)
    if row is None or (row.paid_outside or ZERO) > 0:
        return
    raise HTTPException(
        status_code=409,
        detail=(
            f"Invoice {invoice.invoice_number} was sent by Stripe, so its "
            "payments are recorded from Stripe. For money that came some other "
            "way, mark the invoice paid outside Stripe in the Stripe Dashboard, "
            "press Check Stripe on the invoice, and then enter it here."
        ),
    )


# ── before anything is sent ──────────────────────────────────────────────────


def _is_us(country) -> bool:
    from app.services.addresses import country_line

    return country_line(country) == ""


def _missing_address(what: str, invoice, side: str) -> Optional[str]:
    names = {
        "address1": "street",
        "city": "city",
        "state": "state",
        "zip": "ZIP code",
    }
    missing = [
        name
        for part, name in names.items()
        if not (getattr(invoice, f"{side}_{part}") or "").strip()
    ]
    if not missing:
        return None
    said = (
        missing[0]
        if len(missing) == 1
        else (", ".join(missing[:-1]) + " and " + missing[-1])
    )
    return (
        f"The {what} address on this invoice has no {said}. Stripe Tax needs the "
        "full street address with its ZIP code. Fill it in on the customer, then "
        "on the invoice."
    )


def _has_ship_to(invoice) -> bool:
    return any(
        (getattr(invoice, f"ship_{part}") or "").strip()
        for part in ("address1", "address2", "city", "state", "zip")
    )


def _payer(db: Session, invoice) -> Customer:
    from app.services.sub_customers import payer_for

    return payer_for(db, invoice.customer)


def _email(db: Session, invoice) -> str:
    from app.services.contacts import send_to

    return send_to(db, _payer(db, invoice), "invoice") or send_to(
        db, invoice.customer, "invoice"
    )


def pretax(invoice) -> Decimal:
    return _q(sum((Decimal(str(line.amount or 0)) for line in invoice.lines), ZERO))


def blockers(db: Session, invoice) -> list[str]:
    """Everything that keeps this invoice from being sent through Stripe, each
    a sentence that says what to do. All of it is read here, before Stripe is
    asked for anything."""
    from app.models.email_log import EmailLog
    from app.seed.sandbox_books import is_sandbox
    from app.services.currency import document_currency, home_currency

    if not turned_on(db):
        return [f"Stripe Invoicing is turned off. Turn it on under {SETUP}."]
    if key_mode(db) is None:
        return [f"No Stripe restricted key is saved. Enter one under {SETUP}."]
    if key_mode(db) == "live" and is_sandbox(db):
        return [
            "This company is a developer sandbox, with made-up books. Save a Stripe "
            "test key here, not a live one."
        ]
    if invoice.status == InvoiceStatus.VOID:
        return ["This invoice is void."]
    if invoice.status == InvoiceStatus.DRAFT:
        # not in the books: what Stripe charged would have nothing to post to
        return ["This invoice is a draft. Post it, then send it through Stripe."]
    if invoice.is_sales_receipt:
        return ["A sales receipt is already paid, so there is nothing to send."]

    out = []
    if (invoice.amount_paid or ZERO) != 0:
        out.append(
            "A payment, deposit or credit is already applied to this invoice. "
            "Stripe would ask for the full amount. Unapply it first, or send the "
            "invoice from SlowBooks Pro."
        )
    emailed = (
        db.query(EmailLog.id)
        .filter_by(entity_type="invoice", entity_id=invoice.id, status="sent")
        .first()
    )
    if emailed or invoice.status != InvoiceStatus.OPEN:
        out.append(
            "This invoice was already sent, so the customer would get a second "
            "one with other figures. Void it, duplicate it, and send the copy "
            "through Stripe."
        )
    home = home_currency(db)
    if home != "USD" or document_currency(invoice, db) != home:
        out.append(
            "Only an invoice in US dollars can be sent through Stripe. Send this "
            "one from SlowBooks Pro."
        )
    if invoice.pay_application_id is not None or (
        (invoice.retainage_held or 0) != 0 or (invoice.retainage_released or 0) != 0
    ):
        out.append(
            "This invoice comes from a pay application or holds retainage, which "
            "a Stripe invoice can't show. Send it from SlowBooks Pro."
        )
    if invoice.is_pledge:
        out.append("A pledge is not a sale. Send it from SlowBooks Pro.")
    lines = list(invoice.lines)
    if any((line.amount or 0) < 0 for line in lines):
        out.append(
            "This invoice has a line below zero (a discount, a deposit or a "
            "credit), and Stripe Tax takes none. Lower the price of the line it "
            "belongs to instead, and take the negative line off."
        )
    elif pretax(invoice) < LEAST_TOTAL:
        out.append("The least Stripe can charge is $0.50.")
    if pretax(invoice) != _q(invoice.subtotal or 0):
        out.append(
            "This invoice's subtotal is not the sum of its lines, so Stripe's "
            "total would differ. Send it from SlowBooks Pro."
        )
    if not lines or len(lines) > MOST_LINES:
        out.append(f"Stripe takes from 1 to {MOST_LINES} lines on an invoice.")
    if invoice.date > date.today():
        out.append("This invoice is dated in the future. Send it on its date.")
    closing = get_closing_date(db)
    if closing is not None and invoice.date <= closing:
        out.append(
            "This invoice is dated in a closed period, so the tax Stripe works "
            "out could not be recorded. Change its date first."
        )
    if not _email(db, invoice):
        out.append(
            f"{_payer(db, invoice).name} has no email address. Stripe sends the "
            "invoice by email; enter one on the customer."
        )
    for what, side, country in (
        ("Bill To", "bill", invoice.bill_to_country),
        ("Ship To", "ship", invoice.ship_to_country),
    ):
        if side == "ship" and not _has_ship_to(invoice):
            continue
        missing = _missing_address(what, invoice, side)
        if missing:
            out.append(missing)
        if not _is_us(country):
            out.append(
                f"The {what} address is outside the United States. Send this "
                "invoice from SlowBooks Pro."
            )
    return out


def tax_code(line) -> str:
    item = line.item
    if item is None:
        return SERVICES
    return item.stripe_tax_code or CODE_BY_TYPE.get(item.item_type, SERVICES)


def remarks(db: Session, invoice) -> list[str]:
    """What a person should know before sending; nothing here stops it."""
    out = []
    if key_mode(db) == "test":
        out.append(
            "The saved key is a test key: no money moves and the customer gets "
            "no invoice, but the invoice and its test payments are recorded in "
            "these books. Use it only in a developer sandbox company."
        )
    if any(line.is_taxable is False for line in invoice.lines) and (
        not invoice.tax_exempt
    ):
        out.append(
            "Some lines are not ticked Taxable. Stripe Tax decides by each "
            "item's Stripe tax code instead, so check the code on those items."
        )
    if (invoice.tax_amount or 0) != 0:
        out.append(
            f"The ${invoice.tax_amount:,.2f} of tax on this invoice was worked "
            "out here. What Stripe Tax works out will take its place."
        )
    if any(len(line.description or "") > MOST_WORDS for line in invoice.lines):
        out.append(
            f"Stripe takes {MOST_WORDS} characters for a line's description. The "
            "rest of a longer one is left off the invoice it sends."
        )
    if len(_footer(invoice)) > MOST_FOOTER:
        out.append(
            "The notes are longer than Stripe takes, so the end of them is left "
            "off the invoice it sends."
        )
    return out


def _notes(invoice) -> str:
    return (invoice.notes or "").strip()


def _footer(invoice) -> str:
    """Our number, and the notes when they are too long for the description."""
    out = f"Our invoice number: {invoice.invoice_number}"
    notes = _notes(invoice)
    return f"{out}\n\n{notes}" if len(notes) > MOST_WORDS else out


# ── the requests ─────────────────────────────────────────────────────────────


class _Refused(Exception):
    """Something Stripe answered that stops this send."""

    def __init__(self, sentence: str):
        super().__init__(sentence)
        self.sentence = sentence


def _step_key(row: StripeInvoice, step: str) -> str:
    return f"sbp-{row.send_key}-{row.attempt}-{step}"


def _begin_step(db: Session, row: StripeInvoice) -> None:
    """Nothing is left unsaved, and no lock held, while Stripe is asked."""
    row.claimed_at = datetime.now()
    db.commit()


def _post(db: Session, api, row, path: str, params: dict, step: str) -> dict:
    _begin_step(db, row)
    return api.post(path, params, _step_key(row, step))


def _address(invoice, side: str) -> dict:
    return {
        "line1": (getattr(invoice, f"{side}_address1") or "").strip(),
        "line2": (getattr(invoice, f"{side}_address2") or "").strip(),
        "city": (getattr(invoice, f"{side}_city") or "").strip(),
        "state": (getattr(invoice, f"{side}_state") or "").strip(),
        "postal_code": (getattr(invoice, f"{side}_zip") or "").strip(),
        "country": "US",
    }


def _customer(db: Session, api: StripeApi, row: StripeInvoice, invoice) -> str:
    """The payer at Stripe, made or brought up to date. Stripe Tax goes by its
    shipping address when it has one, else its billing address."""
    payer = _payer(db, invoice)
    name = invoice.bill_to_name or payer.name
    params = {
        "name": name,
        "email": _email(db, invoice),
        "address": _address(invoice, "bill"),
        "shipping": (
            {"name": name, "address": _address(invoice, "ship")}
            if _has_ship_to(invoice)
            else ""
        ),
        "tax_exempt": "exempt" if invoice.tax_exempt else "none",
        "tax": {"validate_location": "immediately"},
        "metadata": {"slowbooks_customer_id": payer.id},
    }
    known = payer.stripe_customer_id
    if known and payer.stripe_customer_livemode not in (None, api.livemode):
        # made with the other kind of key: that customer is not in this one
        known = None
    if not known and not params["shipping"]:
        del params["shipping"]
    digest = hashlib.sha256(json.dumps([known, params]).encode()).hexdigest()[:16]
    path = f"/v1/customers/{known}" if known else "/v1/customers"
    try:
        answer = _post(db, api, row, path, params, f"customer-{digest}")
    except StripeProblem as exc:
        if exc.code == "resource_missing" and known:
            raise _Refused(
                f"The Stripe customer id on {payer.name} is not in this Stripe "
                "account. Clear it on the customer, and a new one is made."
            ) from None
        if exc.code == "customer_tax_location_invalid":
            raise _Refused(
                "Stripe Tax does not recognize the customer's address. Check the "
                "street, city, state and ZIP code."
            ) from None
        raise
    payer.stripe_customer_id = answer["id"]
    payer.stripe_customer_livemode = api.livemode
    row.stripe_customer_id = answer["id"]
    db.commit()
    if answer.get("balance"):
        raise _Refused(
            f"{payer.name} has a customer balance at Stripe, which Stripe would "
            "add to this invoice or take off it. Clear it in the Stripe "
            "Dashboard first."
        )
    return answer["id"]


def _plain(number: Decimal) -> str:
    return format(Decimal(number).normalize(), "f")


def _cut(words: str, told: str) -> str:
    """The line's words, cut so that the quantity told after them stays."""
    return words[: MOST_WORDS - len(told)] + told


def _items(invoice) -> tuple[list[dict], Optional[dict]]:
    """The invoice's lines as Stripe's, and its shipping cost. A whole
    quantity at a whole-cent price goes as it is. Anything else goes as one,
    at the line's own rounded amount, with the quantity told in words: Stripe
    takes whole quantities only, and would round on its own."""
    items, shipping = [], None
    for number, line in enumerate(invoice.lines, start=1):
        amount = _q(line.amount or 0)
        code = tax_code(line)
        told = ""
        words = (line.description or "").strip() or (
            line.item.name if line.item else "Invoice line"
        )
        if code in SHIPPING_CODES and shipping is None and amount > 0:
            shipping = {
                "shipping_rate_data": {
                    "display_name": words[:100],
                    "type": "fixed_amount",
                    "fixed_amount": {"amount": cents(amount), "currency": "usd"},
                    "tax_behavior": "exclusive",
                    "tax_code": code,
                }
            }
            continue
        quantity = Decimal(str(line.quantity if line.quantity is not None else 1))
        rate = Decimal(str(line.rate or 0))
        if quantity > 0 and quantity == int(quantity) and rate == _q(rate):
            count, unit = int(quantity), rate
        else:
            count, unit = 1, amount
            if quantity != 1:
                told = f" ({_plain(quantity)} at ${_plain(rate)})"
        params = {
            "description": _cut(words, told),
            "quantity": count,
            "metadata": {"slowbooks_line": number},
        }
        # Stripe takes a product or a tax code on a line, never both, and a code
        # put on afterwards changes the product itself. The item's own code is
        # what decides the tax, so it goes, and the product is only noted.
        product = line.item.stripe_product_id if line.item else None
        if product and not line.item.stripe_tax_code:
            params["price_data"] = {
                "currency": "usd",
                "product": product,
                "unit_amount_decimal": cents(unit),
                "tax_behavior": "exclusive",
            }
        else:
            params["currency"] = "usd"
            params["unit_amount_decimal"] = cents(unit)
            params["tax_behavior"] = "exclusive"
            params["tax_code"] = code
            if product:
                params["metadata"]["stripe_product"] = product
        items.append(params)
    return items, shipping


def _metadata(db: Session, invoice, row: StripeInvoice) -> dict:
    from app.models.classes import TxnClass
    from app.models.jobs import Job

    out = {
        "slowbooks_key": row.send_key,
        "slowbooks_invoice": invoice.invoice_number,
    }
    klass = db.get(TxnClass, invoice.class_id) if invoice.class_id else None
    job = db.get(Job, invoice.job_id) if invoice.job_id else None
    if klass is not None:
        out["class"] = klass.name[:500]
    if job is not None:
        out["job"] = job.name[:500]
    if invoice.po_number:
        out["po_number"] = invoice.po_number
    return out


def _draft(db: Session, api: StripeApi, row: StripeInvoice, invoice) -> str:
    """A draft with every line on it, whose total before tax is the books'."""
    customer = _customer(db, api, row, invoice)
    items, shipping = _items(invoice)
    started = row.started_at.date()
    due = invoice.due_date or invoice.date
    params = {
        "customer": customer,
        "collection_method": "send_invoice",
        "days_until_due": max((due - started).days, 0),
        # Stripe never moves it on by itself: no sending, no reminders
        "auto_advance": False,
        "automatic_tax": {"enabled": True},
        # none of the customer's discounts, and none of its waiting items
        "discounts": "",
        "pending_invoice_items_behavior": "exclude",
        "description": (
            _notes(invoice) if 0 < len(_notes(invoice)) <= MOST_WORDS else None
        ),
        "footer": _footer(invoice)[:MOST_FOOTER],
        "metadata": _metadata(db, invoice, row),
        "shipping_cost": shipping,
    }
    if invoice.date != started:
        noon = datetime(invoice.date.year, invoice.date.month, invoice.date.day, 12)
        params["effective_at"] = int(noon.timestamp())
    made = _post(db, api, row, "/v1/invoices", params, "invoice")
    row.stripe_invoice_id = made["id"]
    row.stripe_status = made.get("status")
    db.commit()
    # the last line first: Stripe shows the newest on top
    for number, item in reversed(list(enumerate(items, start=1))):
        _post(
            db,
            api,
            row,
            "/v1/invoiceitems",
            {"customer": customer, "invoice": made["id"], **item},
            f"line-{number}",
        )
    return made["id"]


def figures(at_stripe: dict) -> tuple[Decimal, Decimal, Decimal]:
    """(before tax, tax, total) of Stripe's invoice. The tax is the difference
    of Stripe's own two totals, so shipping's tax is in it."""
    total = int(at_stripe.get("total") or 0)
    before = at_stripe.get("total_excluding_tax")
    if before is None:
        before = total - sum(
            int(t.get("amount") or 0) for t in at_stripe.get("total_taxes") or []
        )
    return dollars(before), dollars(total - int(before)), dollars(total)


def _delete_draft(db: Session, api: StripeApi, row: StripeInvoice) -> None:
    _begin_step(db, row)
    api.delete(f"/v1/invoices/{row.stripe_invoice_id}")


def taxed_amount(api: StripeApi, kind: str, document: dict) -> Decimal:
    """How much of an invoice or a credit note was taxed (`kind` is "invoices"
    or "credit_notes"). Several jurisdictions tax the same line, so a line
    counts once, at the most any of them taxed."""
    taxable = 0
    for line in api.every(f"/v1/{kind}/{document['id']}/lines"):
        taxed = [t for t in line.get("taxes") or [] if int(t.get("amount") or 0)]
        taxable += max([int(t.get("taxable_amount") or 0) for t in taxed], default=0)
    shipping = document.get("shipping_cost") or {}
    if int(shipping.get("amount_tax") or 0):
        taxable += int(shipping.get("amount_subtotal") or 0)
    return dollars(taxable)


def _tax_parts(api: StripeApi, at_stripe: dict) -> tuple[Decimal, list[dict]]:
    """(the amount that was taxed, the tax as Stripe breaks it down)."""
    taxable = taxed_amount(api, "invoices", at_stripe)
    shares = []
    for tax in at_stripe.get("total_taxes") or []:
        if not int(tax.get("amount") or 0):
            continue
        rate = (tax.get("tax_rate_details") or {}).get("tax_rate")
        rate = rate if isinstance(rate, dict) else {}
        name = " ".join(
            str(rate[k]) for k in ("jurisdiction", "display_name") if rate.get(k)
        )
        shares.append(
            {
                "name": name or "Sales tax",
                "state": rate.get("state") or "",
                "percent": str(rate.get("percentage") or ""),
                "amount": str(dollars(tax["amount"])),
            }
        )
    return taxable, shares


def read_invoice(api: StripeApi, stripe_id: str) -> dict:
    path = f"/v1/invoices/{stripe_id}"
    expand = ["amount_paid_off_stripe"]
    try:
        return api.get(path, expand=[*expand, "total_taxes.tax_rate_details.tax_rate"])
    except StripeProblem as exc:
        if exc.status != 403:
            raise
        # The key may read invoices and not tax rates, which only name the tax:
        # no reason to leave a final invoice out of the books.
        return api.get(path, expand=expand)


def note_status(row: StripeInvoice, at_stripe: dict) -> None:
    row.stripe_status = at_stripe.get("status")
    row.stripe_number = at_stripe.get("number") or row.stripe_number
    row.hosted_url = at_stripe.get("hosted_invoice_url") or row.hosted_url
    row.checked_at = datetime.now()


# ── one send ─────────────────────────────────────────────────────────────────


# a send that stopped on the way, and can be carried on
UNFINISHED = (UNKNOWN, MISMATCH)


def _claim(db: Session, invoice, api: StripeApi, states: tuple) -> StripeInvoice:
    """This request, and no other, works on the invoice now. `states` are the
    ones it was read in and may be taken from: a row another request has moved
    on since is not taken."""
    now = datetime.now()
    row = row_for(db, invoice.id)
    if row is None:
        row = StripeInvoice(
            invoice_id=invoice.id,
            send_key=uuid.uuid4().hex,
            attempt=1,
            state=SENDING,
            livemode=api.livemode,
            started_at=now,
            claimed_at=now,
        )
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
        except IntegrityError:
            _busy()
        db.commit()
        return row
    free = StripeInvoice.state.in_(states)
    if states != (NOT_SENT,):
        left = and_(
            StripeInvoice.state == SENDING, StripeInvoice.claimed_at < now - STALE
        )
        free = or_(free, left)
    taken = (
        db.query(StripeInvoice)
        .filter(StripeInvoice.id == row.id, free)
        .update(
            {StripeInvoice.state: SENDING, StripeInvoice.claimed_at: now},
            synchronize_session=False,
        )
    )
    db.commit()
    db.refresh(row)
    if not taken:
        if row.state in (SENT, VOID):
            raise HTTPException(
                status_code=409,
                detail=f"Stripe already has invoice {invoice.invoice_number}"
                + (", and it is void there." if row.state == VOID else ", sent."),
            )
        _busy()
    return row


def _busy():
    raise HTTPException(
        status_code=409,
        detail="This invoice is being sent through Stripe now. Wait a minute and "
        "look again.",
    )


def _keep_off_online(row: StripeInvoice, invoice) -> None:
    """The Pay Online link and Stripe's own page must not both collect it."""
    row.was_kept_off_online = bool(invoice.no_online_payment)
    invoice.no_online_payment = True


def back_to_not_sent(db: Session, row: StripeInvoice, invoice, why: Optional[str]):
    """Nothing of it is left at Stripe, and here it is as it was."""
    if not row.was_kept_off_online and invoice.no_online_payment:
        invoice.no_online_payment = False
        invoice.payment_token = str(uuid.uuid4())
    row.state = NOT_SENT
    row.attempt += 1
    row.problem = why
    for field in (
        "stripe_invoice_id",
        "stripe_number",
        "stripe_status",
        "hosted_url",
        "books_pretax",
        "stripe_pretax",
        "stripe_tax",
        "stripe_taxable",
        "stripe_total",
        "tax_parts",
    ):
        setattr(row, field, None)
    db.commit()


def _lost(db: Session, row: StripeInvoice, exc: StripeProblem) -> None:
    db.rollback()
    row.state = UNKNOWN
    if exc.answered and exc.status >= 500:
        # Stripe answers the same key the same way again, errors included
        row.attempt += 1
    row.problem = (
        f"{exc.sentence} Whether Stripe has the invoice is not known yet. Press "
        "Send through Stripe again: it asks Stripe first, and does not make a "
        "second invoice."
    )
    db.commit()


def find_at_stripe(api: StripeApi, row: StripeInvoice) -> Optional[dict]:
    """The invoice this row made, by its id or, when that answer was lost, by
    the key it carries."""
    if row.stripe_invoice_id:
        try:
            return read_invoice(api, row.stripe_invoice_id)
        except StripeProblem as exc:
            if exc.code == "resource_missing":
                return None
            raise
    if not row.stripe_customer_id:
        return None
    for found in api.every("/v1/invoices", customer=row.stripe_customer_id):
        if (found.get("metadata") or {}).get("slowbooks_key") != row.send_key:
            continue
        if found.get("status") != "void":
            return read_invoice(api, found["id"])
    return None


def _why_not_recorded(db: Session, row, invoice, at_stripe) -> Optional[str]:
    """What is wrong with Stripe's final figures, or None."""
    before, tax, total = figures(at_stripe)
    ours = pretax(invoice)
    row.books_pretax, row.stripe_pretax = ours, before
    row.stripe_tax, row.stripe_total = tax, total
    automatic = at_stripe.get("automatic_tax") or {}
    if not automatic.get("enabled") or automatic.get("status") != "complete":
        return "Stripe finished the invoice without working out the tax."
    if before != ours:
        return (
            f"Stripe's total before tax is ${before:,.2f} and this invoice's is "
            f"${ours:,.2f}, a difference of ${abs(before - ours):,.2f}."
        )
    if tax < 0:
        return "Stripe's tax is less than zero."
    return None


MISMATCH_HELP = (
    " Nothing was recorded here and Stripe has not emailed it. Press Cancel at "
    "Stripe to void it there; this invoice can then be changed and sent again."
)


def settle_final(db: Session, api, row, invoice, at_stripe: dict) -> bool:
    """Take a final invoice into the books. False leaves it a mismatch, with
    nothing posted."""
    note_status(row, at_stripe)
    why = _why_not_recorded(db, row, invoice, at_stripe)
    if why is None:
        taxable, parts = _tax_parts(api, at_stripe)
        row.stripe_taxable, row.tax_parts = taxable, json.dumps(parts)
        db.commit()
        try:
            _record(db, row, invoice)
        except HTTPException as exc:
            db.rollback()
            why = f"It could not be recorded here: {_words(exc)}"
        else:
            return True
    row.state = MISMATCH
    row.problem = why + MISMATCH_HELP
    db.commit()
    return False


def _words(exc: HTTPException) -> str:
    detail = exc.detail
    if isinstance(detail, dict):
        detail = detail.get("message") or ""
    return str(detail)


def _record(db: Session, row: StripeInvoice, invoice) -> None:
    """The invoice takes Stripe's tax and total, and is posted again with
    them. Its rate is nothing: no rate of ours made this tax."""
    from app.models.transactions import Transaction
    from app.routes.invoices.helpers import (
        _post_invoice_journal,
        _reverse_and_delete_journal,
        invoice_customer_name,
    )
    from app.services.bank_posting import assert_not_reconciled
    from app.services.closing_date import check_closing_date

    check_closing_date(db, invoice.date)
    entry = db.get(Transaction, invoice.transaction_id or 0)
    if entry is not None:
        assert_not_reconciled(entry)
        _reverse_and_delete_journal(db, entry.id)
    invoice.tax_rate = ZERO
    invoice.tax_amount = row.stripe_tax
    invoice.total = row.stripe_total
    posted = _post_invoice_journal(
        db,
        invoice,
        list(invoice.lines),
        invoice_customer_name(invoice) or "",
        existing_transaction=entry,
    )
    invoice.transaction_id = posted.id
    invoice.status = InvoiceStatus.SENT
    invoice.stripe_invoice_number = row.stripe_number
    row.state = RECORDED
    row.problem = None
    settled(db, invoice)
    db.commit()


def _refuse(db: Session, api, row, invoice, sentence: str) -> None:
    """Take back what was made at Stripe so far, and say why."""
    db.rollback()
    if row.stripe_invoice_id:
        try:
            _delete_draft(db, api, row)
        except StripeProblem as exc:
            if exc.code != "resource_missing":
                row.state = UNKNOWN
                row.problem = (
                    f"{sentence} The draft at Stripe could not be deleted "
                    f"({exc.sentence}) Press Cancel at Stripe to try again."
                )
                db.commit()
                return
    back_to_not_sent(db, row, invoice, sentence)


def send(db: Session, invoice) -> StripeInvoice:
    """Send the invoice, or carry on a send that did not finish. Ends with the
    row saying where it stands; only a send that cannot begin raises."""
    from app.services.payments import refuse_open_checkout

    row = row_for(db, invoice.id)
    if row is None or row.state == NOT_SENT:
        why = blockers(db, invoice)
        if why:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "stripe_invoice_blocked",
                    "message": " ".join(why),
                    "reasons": why,
                },
            )
        refuse_open_checkout(db, invoice)
        api = connection(db)
        fresh, states = True, (NOT_SENT,)
    else:
        api = connection_for(db, row)
        fresh, states = False, (*UNFINISHED, RECORDED)
    row = _claim(db, invoice, api, states)
    db.refresh(invoice)
    invoice_id = invoice.id
    try:
        if fresh:
            row.livemode = api.livemode
            row.started_at = datetime.now()
            row.problem = row.notices = None
            _keep_off_online(row, invoice)
            db.commit()
            at_stripe = None
        else:
            at_stripe = find_at_stripe(api, row)
            status = at_stripe.get("status") if at_stripe else None
            if _booked(row, invoice) and status in (None, "draft", "void"):
                row.state = RECORDED
                row.problem = (
                    "Stripe no longer has this invoice open. Press Check Stripe, "
                    "or void the invoice here and send a new one."
                )
                db.commit()
                return row
            if status == "void":
                back_to_not_sent(
                    db, row, invoice, "It was void at Stripe. Send it again."
                )
                return row
            if status == "draft":
                row.stripe_invoice_id = at_stripe["id"]
                _delete_draft(db, api, row)
                at_stripe = None
                row.attempt += 1
            row.stripe_invoice_id = at_stripe["id"] if at_stripe else None
            db.commit()
        if at_stripe is None:
            stripe_id = _draft(db, api, row, invoice)
            before = figures(api.get(f"/v1/invoices/{stripe_id}"))[0]
            if before != pretax(invoice):
                raise _Refused(
                    f"Stripe's total before tax came to ${before:,.2f} and this "
                    f"invoice's is ${pretax(invoice):,.2f}, a difference of "
                    f"${abs(before - pretax(invoice)):,.2f}. Nothing was sent."
                )
            _post(
                db,
                api,
                row,
                f"/v1/invoices/{stripe_id}/finalize",
                {"auto_advance": False},
                "finalize",
            )
            at_stripe = read_invoice(api, stripe_id)
        if _booked(row, invoice):
            note_status(row, at_stripe)
        elif not settle_final(db, api, row, invoice, at_stripe):
            return row
    except _Refused as exc:
        _refuse(db, api, row, invoice, exc.sentence)
        return row
    except StripeProblem as exc:
        if exc.lost or _may_be_final(row, exc):
            _lost(db, row, exc)
        else:
            _refuse(db, api, row, invoice, exc.sentence)
        return row
    except Exception:
        # Rolled back before anything is read: after a write that failed, the
        # session answers nothing until it is, the invoice's id included, and
        # the row was left "sending" with no word of why.
        db.rollback()
        logger.exception("sending invoice %s through Stripe stopped", invoice_id)
        _lost(db, row, StripeProblem("SlowBooks Pro stopped in the middle."))
        return row
    _email_it(db, api, row)
    return row


def _booked(row: StripeInvoice, invoice) -> bool:
    return bool(invoice.stripe_invoice_number) and row.stripe_total is not None


def _may_be_final(row: StripeInvoice, exc: StripeProblem) -> bool:
    """A request failed with the invoice made, and not refused for what is on
    it: asking again could do, and a draft must not be thrown away blindly
    when it may already be final."""
    return bool(row.stripe_invoice_id) and (
        not exc.answered or exc.status in (401, 403, 429)
    )


def _email_it(db: Session, api: StripeApi, row: StripeInvoice) -> None:
    """Have Stripe email the invoice. It is in the books already, so a failure
    leaves only the email to do."""
    if row.stripe_status == "paid":
        row.state = SENT
        row.problem = None
        db.commit()
        return
    try:
        answer = _post(
            db, api, row, f"/v1/invoices/{row.stripe_invoice_id}/send", {}, "send"
        )
    except StripeProblem as exc:
        db.rollback()
        row.state = RECORDED
        if exc.answered:
            row.attempt += 1
        row.problem = (
            "The invoice is final at Stripe and recorded here, but Stripe did "
            f"not confirm emailing it. {exc.sentence} Press Send through Stripe "
            "to try the email again."
        )
        db.commit()
        return
    note_status(row, answer)
    row.state = SENT
    row.sent_at = datetime.now()
    row.problem = None
    db.commit()


# ── taking one back ──────────────────────────────────────────────────────────


def _void_at_stripe(db: Session, api: StripeApi, row: StripeInvoice) -> None:
    """Void it there. An answer that was lost is asked for."""
    path = f"/v1/invoices/{row.stripe_invoice_id}"
    try:
        api.post(f"{path}/void", {}, _step_key(row, "void"))
    except StripeProblem as exc:
        if exc.status in (401, 403):
            raise
        if api.get(path).get("status") != "void":
            raise exc


def cancel(db: Session, invoice) -> StripeInvoice:
    """Give up a send that did not finish. An invoice in the books is voided
    with its own Void."""
    row = row_for(db, invoice.id)
    if row is None or row.state not in (UNKNOWN, MISMATCH, SENDING):
        raise HTTPException(
            status_code=409,
            detail="There is no unfinished send to cancel. To take back an "
            "invoice Stripe sent, void it.",
        )
    api = connection_for(db, row)
    row = _claim(db, invoice, api, UNFINISHED)
    try:
        at_stripe = find_at_stripe(api, row)
        status = at_stripe.get("status") if at_stripe else None
        if status == "paid":
            row.state = MISMATCH
            row.stripe_status = status
            row.problem = (
                "Stripe says this invoice is paid, so it can't be voided there. "
                "Refund it in the Stripe Dashboard, or enter the difference on a "
                "new invoice."
            )
            db.commit()
            return row
        if status and status != "void":
            row.stripe_invoice_id = at_stripe["id"]
            if status == "draft":
                _delete_draft(db, api, row)
            else:
                _begin_step(db, row)
                _void_at_stripe(db, api, row)
    except StripeProblem as exc:
        db.rollback()
        row.state = UNKNOWN
        row.problem = f"It could not be canceled at Stripe. {exc.sentence}"
        db.commit()
        return row
    back_to_not_sent(db, row, invoice, None)
    return row


def _ask(what: str, doing: Callable[[], None]) -> None:
    """A change here that Stripe has to make first; refused when it did not."""
    try:
        doing()
    except StripeProblem as exc:
        raise HTTPException(
            status_code=409,
            detail=f"The invoice was not {what} at Stripe, so nothing was changed "
            f"here. {exc.sentence}",
        ) from None


def void_first(db: Session, invoice) -> None:
    """The invoice is being voided here: void it at Stripe before anything is
    posted. If the void here then fails, the next try finds it done there."""
    row = held(db, invoice.id)
    if row is None or row.state == VOID:
        return
    if row.state not in IN_THE_BOOKS:
        refuse_if_held(db, invoice, "voided")
    api = connection_for(db, row)
    _ask("voided", lambda: _void_at_stripe(db, api, row))
    row.stripe_status = "void"
    row.state = VOID


def write_off_first(db: Session, invoice, amount: Decimal) -> Optional[StripeInvoice]:
    """The balance is being written off here: mark the invoice uncollectible
    at Stripe first. Stripe knows no partial write-off."""
    row = held(db, invoice.id)
    if row is None or row.state == VOID:
        return None
    if row.state not in IN_THE_BOOKS:
        refuse_if_held(db, invoice, "written off")
    if (row.paid_outside or ZERO) > 0:
        return None
    if amount != _q(invoice.balance_due):
        refuse_if_held(db, invoice, "written off in part")
    if row.stripe_status == "uncollectible":
        return row
    api = connection_for(db, row)
    path = f"/v1/invoices/{row.stripe_invoice_id}"
    # The caller read the balance under a lock, which on SQLite is the whole
    # file's: it is let go while Stripe is asked, and the balance read again.
    db.commit()

    def mark():
        try:
            api.post(f"{path}/mark_uncollectible", {}, _step_key(row, "uncollectible"))
        except StripeProblem as exc:
            if exc.status in (401, 403):
                raise
            if api.get(path).get("status") != "uncollectible":
                raise exc

    _ask("marked uncollectible", mark)
    row.stripe_status = "uncollectible"
    db.commit()
    from app.routes.invoices.lifecycle import _locked_invoice

    if _q(_locked_invoice(db, invoice.id).balance_due or ZERO) != amount:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="The invoice's balance changed while Stripe was asked, so "
            "nothing was written off here. Open the invoice again, and press "
            "Check Stripe.",
        )
    return row


# ── what the screen shows ────────────────────────────────────────────────────


def view(db: Session, invoice, sees_link: bool = True) -> dict:
    """Where the invoice stands with Stripe; no key, whole or in part."""
    row = row_for(db, invoice.id)
    on = turned_on(db)
    out = {
        "enabled": on,
        "key_mode": key_mode(db),
        "state": row.state if row else NOT_SENT,
        "blockers": [],
        "remarks": [],
        "problem": row.problem if row else None,
        "notices": json.loads(row.notices) if row and row.notices else [],
    }
    if out["state"] == NOT_SENT:
        if on:
            out["blockers"] = blockers(db, invoice)
            out["remarks"] = remarks(db, invoice)
            out["email"] = _email(db, invoice)
        return out
    out.update(
        livemode=row.livemode,
        stripe_number=row.stripe_number,
        stripe_status=row.stripe_status,
        hosted_url=row.hosted_url if sees_link else None,
        books_pretax=_money(row.books_pretax),
        stripe_pretax=_money(row.stripe_pretax),
        stripe_tax=_money(row.stripe_tax),
        stripe_total=_money(row.stripe_total),
        tax_parts=json.loads(row.tax_parts) if row.tax_parts else [],
        sent_at=row.sent_at.isoformat() if row.sent_at else None,
        checked_at=row.checked_at.isoformat() if row.checked_at else None,
    )
    if row.stripe_status == "uncollectible" and row.stripe_tax:
        out["remarks"] = [
            "Stripe Tax takes the sales tax of an uncollectible invoice off its "
            f"reports. The ${row.stripe_tax:,.2f} is still in Sales Tax Payable "
            "here, because each state has its own rule for tax on a bad debt."
        ]
    if row.state in IN_THE_BOOKS and not row.stripe_tax and not invoice.tax_exempt:
        out["remarks"] = [
            "Stripe Tax added no sales tax. That is right when these items are "
            "not taxed there, or you were not registered in that state on the "
            "invoice's date. Registrations are kept in the Stripe Dashboard, "
            "under Tax."
        ]
    return out


def _money(amount) -> Optional[str]:
    return None if amount is None else str(_q(amount))
