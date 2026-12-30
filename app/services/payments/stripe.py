# ============================================================================
# Stripe provider — wraps the official `stripe` SDK behind PaymentProvider.
# Moved from app/services/stripe_service.py in the provider-abstraction
# refactor; the SDK calls are unchanged.
# ============================================================================

import logging
import re
from decimal import Decimal
from typing import Mapping, Optional

import stripe

from app.models.invoices import Invoice
from app.services.payments.base import CheckoutSession, PaymentProvider, PaymentResult
from app.services.payments.clearing import clearing_enabled
from app.services.donor_documents import document_label
from app.services.terminology import document_reference, terms_for

logger = logging.getLogger(__name__)

# The SDK otherwise creates a persistent telemetry ID and sends it, platform
# details, and previous-request metrics alongside operator-initiated API calls.
stripe.enable_telemetry = False
# Its own logger writes Stripe's sentence for an error at INFO, and that
# sentence quotes part of a key it refuses. Warnings and up only, wherever
# the root logger is set.
logging.getLogger("stripe").setLevel(logging.WARNING)


# stripe-python 8 and later name it at the top; the pin's oldest still has
# the old module too
_StripeError = getattr(stripe, "StripeError", None) or stripe.error.StripeError
_CODE_RE = re.compile(r"[a-z0-9_]{1,64}")


def _in_our_words(exc, doing: str) -> ValueError:
    """An error of Stripe's, as a sentence of ours: what was being done, the
    HTTP status and Stripe's code. Stripe's own sentence is not carried. For
    a key it refuses it quotes the key's first characters and its last four,
    and that sentence went to the log with the traceback."""
    status = getattr(exc, "http_status", None)
    code = getattr(exc, "code", None)
    parts = []
    if isinstance(status, int):
        parts.append(f"HTTP {status}")
    if isinstance(code, str) and _CODE_RE.fullmatch(code):
        parts.append(code)
    if not parts:
        parts.append(type(exc).__name__)
    return ValueError(f"Stripe {doing} failed ({', '.join(parts)})")


def _plain(obj):
    """A Stripe payload as plain dicts and lists, whatever the SDK handed us.

    stripe-python 8+ returns StripeObjects that are no longer dicts: they
    index like one (``session["id"]``) but have no ``.get`` (2.30.0 gate
    W-45, "'get' is a dict method, but a Session is not a dict"). Older
    SDKs returned dict subclasses, and the tests hand in dicts. Every
    reader below takes what this returns, so it reads the same under any
    SDK within the requirements pin."""
    if hasattr(obj, "to_dict") and not isinstance(obj, dict):
        obj = obj.to_dict()
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_plain(v) for v in obj]
    return obj


def _named_invoice(session: dict) -> Optional[int]:
    """The invoice id this app put in the session's metadata when it opened
    the checkout; None for a session that carries none it can read."""
    metadata = session.get("metadata")
    value = metadata.get("invoice_id") if isinstance(metadata, dict) else None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _in_usd(session: dict) -> bool:
    """Every checkout is opened in US dollars (_open_checkout)."""
    currency = session.get("currency")
    return isinstance(currency, str) and currency.lower() == "usd"


class StripeProvider(PaymentProvider):
    name = "stripe"
    display_name = "Stripe"
    settings_keys = (
        "stripe_enabled",
        "stripe_publishable_key",
        "stripe_secret_key",
        "stripe_webhook_secret",
        "stripe_clearing_enabled",
        "stripe_clearing_account_id",
        "stripe_fee_account_id",
    )
    secret_keys = ("stripe_secret_key", "stripe_webhook_secret")

    def is_configured(self, settings: Mapping[str, str]) -> bool:
        return bool(settings.get("stripe_secret_key"))

    def create_checkout(
        self, invoice: Invoice, settings: Mapping[str, str], base_url: str
    ) -> CheckoutSession:
        # what the payer sees on the hosted page; the ids and metadata
        # the webhook resolves by are untouched
        terms = terms_for(settings)
        amount_cents = int(Decimal(str(invoice.balance_due)) * 100)

        customer_email = None
        if invoice.customer and invoice.customer.email:
            customer_email = invoice.customer.email

        try:
            session = self._open_checkout(
                invoice,
                terms,
                amount_cents,
                customer_email,
                base_url,
                settings["stripe_secret_key"],
            )
        except _StripeError as exc:
            raise _in_our_words(exc, "checkout") from None
        return CheckoutSession(url=session.url, external_id=session.id)

    @staticmethod
    def _open_checkout(invoice, terms, amount_cents, customer_email, base_url, api_key):
        # the key goes with the call and is never set on the SDK's module: a
        # server holds several company files, each with a key of its own
        return stripe.checkout.Session.create(
            api_key=api_key,
            payment_method_types=["card"],
            mode="payment",
            line_items=[
                {
                    "price_data": {
                        "currency": "usd",
                        "product_data": {
                            "name": document_reference(
                                document_label(invoice, terms), invoice.invoice_number
                            ),
                            "description": f"Payment for {document_label(invoice, terms).lower()} #{invoice.invoice_number}",
                        },
                        "unit_amount": amount_cents,
                    },
                    "quantity": 1,
                }
            ],
            metadata={
                "invoice_id": str(invoice.id),
                "payment_token": invoice.payment_token,
            },
            customer_email=customer_email,
            success_url=f"{base_url}/pay/{invoice.payment_token}?status=success&provider=stripe",
            cancel_url=f"{base_url}/pay/{invoice.payment_token}?status=cancelled&provider=stripe",
        )

    def verify_webhook(
        self, payload: bytes, headers: Mapping[str, str], settings: Mapping[str, str]
    ) -> Optional[PaymentResult]:
        webhook_secret = settings.get("stripe_webhook_secret", "")
        if not webhook_secret:
            raise ValueError("Webhook secret not configured")
        sig_header = headers.get("stripe-signature", "")
        try:
            event = stripe.Webhook.construct_event(payload, sig_header, webhook_secret)
        except Exception as exc:
            raise ValueError("Invalid webhook signature") from exc

        if event["type"] != "checkout.session.completed":
            return self._sent_invoice(event)

        session = _plain(event["data"]["object"])
        # A signed event is not always one of this company file's checkouts:
        # the Stripe account also sends the sessions of Payment Links and of
        # other tools. One without the invoice id this app sets, not paid
        # yet, or not in the currency the checkout was opened in, is no
        # payment here. The route then ties the session to the invoice that
        # holds its id.
        session_id = session.get("id")
        invoice_id = _named_invoice(session)
        if not isinstance(session_id, str) or invoice_id is None:
            return None
        if session.get("payment_status") != "paid" or not _in_usd(session):
            return None
        amount_cents = session.get("amount_total") or 0
        return PaymentResult(
            status="paid",
            external_id=session_id,
            amount=Decimal(amount_cents) / Decimal("100"),
            invoice_id=invoice_id,
            fee=self._maybe_fee(session, settings),
            raw=dict(session),
        )

    @staticmethod
    def _sent_invoice(event) -> Optional[PaymentResult]:
        """An event of an invoice sent through Stripe Invoicing (#1692): which
        invoice to ask Stripe about, and nothing else of it is used."""
        kind = event["type"]
        thing = _plain(event["data"]["object"])
        if kind.startswith("invoice."):
            invoice_id = thing.get("id")
        elif kind.startswith("credit_note."):
            invoice_id = thing.get("invoice")
        else:
            return None
        if not isinstance(invoice_id, str):
            return None
        return PaymentResult(status="stripe_invoice", external_id=invoice_id)

    def poll_status(
        self, external_id: str, settings: Mapping[str, str]
    ) -> PaymentResult:
        try:
            session = _plain(
                stripe.checkout.Session.retrieve(
                    external_id, api_key=settings["stripe_secret_key"]
                )
            )
        except _StripeError as exc:
            raise _in_our_words(exc, "checkout lookup") from None
        paid = session.get("payment_status") == "paid"
        cancelled = session.get("status") == "expired"
        amount_cents = session.get("amount_total") or 0
        invoice_id = _named_invoice(session)
        if paid and not _in_usd(session):
            # paid in a currency no checkout is opened in here: not recorded
            return PaymentResult(
                status="unknown", external_id=external_id, raw=dict(session)
            )
        return PaymentResult(
            status="paid" if paid else ("cancelled" if cancelled else "pending"),
            external_id=external_id,
            amount=Decimal(amount_cents) / Decimal("100") if paid else None,
            invoice_id=invoice_id,
            fee=self._maybe_fee(session, settings) if paid else None,
            raw=dict(session),
        )

    # -- fee -------------------------------------------------------------

    def _maybe_fee(self, session, settings: Mapping[str, str]) -> Optional[Decimal]:
        """The Stripe processing fee for this checkout, or None.

        Only fetched when the clearing setting is on. The fee lives on the
        balance transaction behind the session's PaymentIntent, so it takes
        one extra retrieve with the charge and balance transaction expanded.
        Any failure returns None and never blocks recording the payment."""
        if not clearing_enabled(settings, self.name):
            return None
        try:
            pi_id = session.get("payment_intent")
            if not pi_id:
                return None
            intent = _plain(
                stripe.PaymentIntent.retrieve(
                    pi_id,
                    api_key=settings["stripe_secret_key"],
                    expand=["latest_charge.balance_transaction"],
                )
            )
            charge = intent.get("latest_charge")
            balance_txn = charge.get("balance_transaction") if charge else None
            fee_cents = balance_txn.get("fee") if balance_txn else None
            if fee_cents is None:
                return None
            return Decimal(fee_cents) / Decimal("100")
        except _StripeError as exc:
            logger.warning("%s; recording gross only", _in_our_words(exc, "fee lookup"))
            return None
        except Exception:
            logger.warning(
                "Stripe fee lookup failed; recording gross only", exc_info=True
            )
            return None
