# ============================================================================
# Stripe Invoicing (#1692): send an invoice through Stripe and read back what
# it says of it. The work is in app/services/stripe_invoicing.py and
# stripe_invoicing_sync.py; docs/stripe-invoicing.md is the user's guide.
#
# No answer here carries the restricted key, or any part of it. It is entered
# and replaced under Settings alone, by an administrator.
# ============================================================================

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.invoices import Invoice
from app.models.users import ROLE_ACCOUNTANT, ROLE_READONLY
from app.routes._roles import current_role, require_admin
from app.services import stripe_invoicing, stripe_invoicing_sync
from app.services.payments.stripe_api import StripeProblem

router = APIRouter(prefix="/api/stripe-invoicing", tags=["payments"])


def _invoice(db: Session, invoice_id: int) -> Invoice:
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return invoice


def _answer(db: Session, request: Request, invoice: Invoice) -> dict:
    # Stripe's page takes a payment from anyone who holds its address, so it
    # is shown to who may send an invoice, as our own pay link is (#822)
    sees_link = current_role(request) not in (ROLE_READONLY, ROLE_ACCOUNTANT)
    return stripe_invoicing.view(db, invoice, sees_link)


@router.get("/status")
def stripe_invoicing_status(db: Session = Depends(get_db)):
    """Whether Stripe Invoicing is on, and whether the saved key is a live or
    a test key: `{enabled, key_mode}`, `key_mode` "live", "test" or null for
    no key. The key itself is never returned."""
    return {
        "enabled": stripe_invoicing.turned_on(db),
        "key_mode": stripe_invoicing.key_mode(db),
    }


@router.post("/check-connection")
def check_stripe_connection(request: Request, db: Session = Depends(get_db)):
    """Ask Stripe whether the saved key works and Stripe Tax is set up
    (administrators only): `{ok, key_mode, problems, registrations}`,
    `registrations` the states the account collects tax in. It changes
    nothing, there or here."""
    require_admin(request)
    api = stripe_invoicing.connection(db)
    problems, states = [], []
    try:
        tax = api.get("/v1/tax/settings")
        if tax.get("status") != "active":
            problems.append(
                "Stripe Tax is not set up yet. Finish it in the Stripe Dashboard, "
                "under Tax."
            )
        for place in api.every("/v1/tax/registrations", status="active"):
            us = (place.get("country_options") or {}).get("us") or {}
            if us.get("state"):
                states.append(us["state"])
        if not states:
            problems.append(
                "No state registration is entered at Stripe, so Stripe Tax adds "
                "no sales tax to any invoice. Add yours in the Stripe Dashboard, "
                "under Tax."
            )
        # one read of each thing the key must reach; writing is not tried
        for path in (
            "/v1/customers",
            "/v1/invoices",
            "/v1/credit_notes",
            "/v1/charges",
            "/v1/payment_intents",
            "/v1/balance_transactions",
            "/v1/tax_rates",
        ):
            api.get(path, limit=1)
    except StripeProblem as exc:
        problems.append(exc.sentence)
    return {
        "ok": not problems,
        "key_mode": stripe_invoicing.key_mode(db),
        "problems": problems,
        "registrations": sorted(set(states)),
    }


@router.post("/check-all")
def check_all_stripe_invoices(db: Session = Depends(get_db)):
    """Ask Stripe about every sent invoice that can still change (the ones
    asked about longest ago first, up to 50) and record what is new:
    `{checked, problems: [{invoice_id, problem}]}`. The app does this by
    itself every hour while it is open."""
    stripe_invoicing.connection(db)
    return stripe_invoicing_sync.check_all(db)


@router.get("/invoices/{invoice_id}")
def stripe_invoice_status(
    invoice_id: int, request: Request, db: Session = Depends(get_db)
):
    """Where one invoice stands with Stripe. `state` is not_sent, sending,
    unknown, mismatch, recorded, sent or void; `blockers` are the reasons it
    cannot be sent (not_sent only), `problem` why the last send stopped, and
    `notices` what the last check found that needs a person. Nothing is asked
    of Stripe."""
    return _answer(db, request, _invoice(db, invoice_id))


@router.post("/invoices/{invoice_id}/send")
def send_through_stripe(
    invoice_id: int, request: Request, db: Session = Depends(get_db)
):
    """Send the invoice through Stripe, or carry on a send that did not
    finish. A 422 `stripe_invoice_blocked` with `reasons` when it cannot be
    sent; otherwise the invoice's standing, whose `state` says how far it got
    ("sent" when Stripe emailed it) and whose `problem` says why it stopped."""
    invoice = _invoice(db, invoice_id)
    stripe_invoicing.send(db, invoice)
    return _answer(db, request, invoice)


@router.post("/invoices/{invoice_id}/check")
def check_stripe_invoice(
    invoice_id: int, request: Request, db: Session = Depends(get_db)
):
    """Ask Stripe about the invoice now and record its payments, refunds,
    credit notes, void or uncollectible mark."""
    invoice = _invoice(db, invoice_id)
    stripe_invoicing_sync.check(db, invoice)
    return _answer(db, request, invoice)


@router.post("/invoices/{invoice_id}/cancel")
def cancel_stripe_send(
    invoice_id: int, request: Request, db: Session = Depends(get_db)
):
    """Give up a send that did not finish: whatever Stripe has of it is
    deleted or voided, and the invoice here can be changed again. An invoice
    already recorded is taken back with its own void."""
    invoice = _invoice(db, invoice_id)
    stripe_invoicing.cancel(db, invoice)
    return _answer(db, request, invoice)
