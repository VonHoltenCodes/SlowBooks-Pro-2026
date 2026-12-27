# ============================================================================
# Payment providers package — registry of online-payment integrations.
# ----------------------------------------------------------------------------
# get_provider() resolves a provider name ("stripe", ...) to its stateless
# singleton; unknown names raise KeyError (routes turn that into a 400).
# enabled_providers() reads the settings table once and returns the
# providers that are both enabled and configured — the public pay page
# renders one button per entry.
#
# Same registry shape as app/services/state_tax.
# ============================================================================

from sqlalchemy.orm import Session

from app.models.settings import Settings
from app.services.payments.base import CheckoutSession, PaymentProvider, PaymentResult
from app.services.payments.paypal import PayPalProvider
from app.services.payments.square import SquareProvider
from app.services.payments.stripe import StripeProvider

__all__ = [
    "CheckoutSession",
    "PaymentProvider",
    "PaymentResult",
    "StripeProvider",
    "PayPalProvider",
    "SquareProvider",
    "get_provider",
    "provider_settings",
    "enabled_providers",
    "refuse_open_checkout",
    "invoice_pay_url",
]

_REGISTRY: dict[str, PaymentProvider] = {
    "stripe": StripeProvider(),
    "paypal": PayPalProvider(),
    "square": SquareProvider(),
}


def get_provider(name: str) -> PaymentProvider:
    """Resolve a provider by name. Raises KeyError for unknown names."""
    return _REGISTRY[name]


def all_providers() -> list[PaymentProvider]:
    return list(_REGISTRY.values())


def provider_settings(db: Session, provider: PaymentProvider) -> dict:
    """Load this provider's settings rows as a plain dict ('' when unset)."""
    keys = list(provider.settings_keys)
    from app.services.settings_service import _maybe_decrypt

    rows = db.query(Settings).filter(Settings.key.in_(keys)).all()
    result = {k: "" for k in keys}
    for r in rows:
        result[r.key] = _maybe_decrypt(r.key, r.value)
    return result


def enabled_providers(db: Session) -> list[PaymentProvider]:
    """Providers that are both enabled and configured, registry order."""
    result = []
    for provider in _REGISTRY.values():
        settings = provider_settings(db, provider)
        if provider.is_enabled(settings) and provider.is_configured(settings):
            result.append(provider)
    return result


def invoice_pay_url(db: Session, base_url: str, invoice):
    """The Pay Online link an invoice's email offers, or None: none for an
    invoice kept off online payment (it has no token, #1295), none while no
    provider is enabled, and none while Online Payments is turned off under
    Settings → Company → Features (#1648), so a company never sends a link
    its window does not show. The email preview, the email template
    preview and the send all ask here, so what is shown is what is sent.
    The pay page itself and the providers' webhooks are not asked: a link
    already sent still works and a payment made through it is recorded."""
    if not invoice.payment_token or not enabled_providers(db):
        return None
    from app.services import features

    if not features.area_on(db, "online_payments"):
        return None
    return f"{str(base_url).rstrip('/')}/pay/{invoice.payment_token}"


def refuse_open_checkout(db: Session, invoice) -> None:
    """Refuse turning No online payment on (#1295) while the invoice's last
    online checkout could still take the customer's money.

    The switch ends the pay token, and a checkout already opened from it
    would still take a payment at the provider, then return the customer
    to a /pay/ page that no longer exists (on a desktop install that
    return is what records the payment). So the provider is asked: a
    checkout still open, or paid but not yet recorded here, is refused
    with a sentence saying what to do; one that expired, was cancelled or
    that the provider no longer knows lets the switch go on. A provider
    that cannot be reached is refused too, so the answer is never a guess.
    A provider no longer set up here cannot be asked, and no new checkout
    can be made through it, so it does not hold the switch back."""
    from fastapi import HTTPException

    from app.models.payments import Payment

    name = invoice.checkout_provider
    external_id = invoice.checkout_external_id if name else None
    if not external_id and invoice.stripe_checkout_session_id:
        name, external_id = "stripe", invoice.stripe_checkout_session_id
    if not external_id:
        return
    if db.query(Payment).filter(Payment.reference == external_id).first():
        return
    try:
        provider = get_provider(name)
    except KeyError:
        return
    settings = provider_settings(db, provider)
    if not provider.is_configured(settings):
        return
    try:
        result = provider.poll_status(external_id, settings)
    except Exception:
        raise HTTPException(
            status_code=409,
            detail=(
                f"{provider.display_name} could not be reached to see whether "
                "the online checkout opened for this invoice is still open. "
                "Try No online payment again in a moment."
            ),
        )
    if result.status == "paid":
        raise HTTPException(
            status_code=409,
            detail=(
                f"This invoice was paid online through {provider.display_name}, "
                "and the payment is not recorded yet. Press Check Payment Status "
                "on the invoice to record it."
            ),
        )
    if result.status == "pending":
        raise HTTPException(
            status_code=409,
            detail=(
                f"An online checkout for this invoice is still open at "
                f"{provider.display_name}, so the customer can still pay through "
                "it. Turn on No online payment once it is paid or has expired; "
                "Check Payment Status on the invoice shows which."
            ),
        )
