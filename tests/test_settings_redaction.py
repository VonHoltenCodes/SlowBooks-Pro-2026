"""GET /api/settings must not echo plaintext secrets.

Pre-fix the settings GET returned every stored credential (Stripe secret
key, SMTP password, QBO refresh token, closing-period override password)
in cleartext. Anyone with a session — and anyone who could induce the
operator to share a screenshot or copy a settings URL — saw the values.

Redaction shows SECRET_PLACEHOLDER when a secret is set and "" when it
isn't, so the UI can render a "configured / not configured" state without
ever exposing the value. The PUT round-trips the placeholder as a no-op
so editing any other setting doesn't accidentally overwrite the real
credential with the literal "********".
"""

from tests.made_up import stripe_key
from app.routes.settings import SECRET_KEYS, SECRET_PLACEHOLDER
from tests.stripe_double import make_key


def _set_settings(client, **kwargs):
    r = client.put("/api/settings", json=kwargs)
    assert r.status_code == 200, r.text
    return r.json()


def test_get_redacts_each_secret_key(client, db_session):
    from app.routes.settings import _OAUTH_MANAGED_KEYS
    from app.services.settings_service import set_setting

    writable = {
        k: f"real-{k}-value" for k in SECRET_KEYS if k not in _OAUTH_MANAGED_KEYS
    }
    # the one secret whose shape is checked as it is saved (#1692)
    writable["stripe_invoicing_key"] = make_key()
    _set_settings(client, **writable)
    for key in sorted(set(SECRET_KEYS) & _OAUTH_MANAGED_KEYS):
        set_setting(db_session, key, f"real-{key}-value")
    db_session.commit()

    got = client.get("/api/settings").json()
    for k in SECRET_KEYS:
        assert (
            got[k] == SECRET_PLACEHOLDER
        ), f"settings[{k!r}] leaked plaintext: {got[k]!r}"


def test_get_reports_empty_for_unset_secrets(client):
    got = client.get("/api/settings").json()
    for k in SECRET_KEYS:
        assert got[k] == "", f"unset secret {k!r} reported as {got[k]!r}"


def test_put_placeholder_does_not_overwrite_stored_secret(client, db_session):
    """The UI re-PUTs the GET response when the operator edits one field
    without touching the password. Receiving the placeholder must be a
    no-op rather than overwriting the real secret with "********"."""
    real = stripe_key(mode="live")
    _set_settings(client, stripe_secret_key=real)

    # Read back, prove it's redacted, and submit the redacted value back.
    got = client.get("/api/settings").json()
    assert got["stripe_secret_key"] == SECRET_PLACEHOLDER

    _set_settings(
        client, stripe_secret_key=SECRET_PLACEHOLDER, company_name="Edited Co"
    )

    # Underlying value preserved
    from app.services.settings_service import get_all_settings

    stored = get_all_settings(db_session)
    assert stored["stripe_secret_key"] == real
    assert stored["company_name"] == "Edited Co"


def test_put_real_value_overwrites_secret(client, db_session):
    """The operator can still rotate credentials by submitting a new
    non-placeholder value."""
    old, new = stripe_key(mode="live"), stripe_key(mode="live")
    _set_settings(client, stripe_secret_key=old)
    _set_settings(client, stripe_secret_key=new)

    from app.services.settings_service import get_all_settings

    stored = get_all_settings(db_session)
    assert stored["stripe_secret_key"] == new


def test_non_secret_settings_pass_through(client):
    _set_settings(client, company_name="Acme", invoice_prefix="INV-")
    got = client.get("/api/settings").json()
    assert got["company_name"] == "Acme"
    assert got["invoice_prefix"] == "INV-"


def test_paypal_client_secret_is_masked_on_get(client):
    _set_settings(client, paypal_client_secret="pp-secret-REAL")
    got = client.get("/api/settings").json()
    assert got["paypal_client_secret"] == SECRET_PLACEHOLDER


def test_paypal_placeholder_roundtrip_preserves_secret(client, db_session):
    from app.services.settings_service import get_setting_raw

    _set_settings(client, paypal_client_secret="pp-secret-REAL")
    _set_settings(client, paypal_client_secret=SECRET_PLACEHOLDER)
    assert get_setting_raw(db_session, "paypal_client_secret") == "pp-secret-REAL"


def test_square_secrets_are_masked_on_get(client):
    _set_settings(
        client,
        square_access_token="sq-token-REAL",
        square_webhook_signature_key="sq-sig-REAL",
    )
    got = client.get("/api/settings").json()
    assert got["square_access_token"] == SECRET_PLACEHOLDER
    assert got["square_webhook_signature_key"] == SECRET_PLACEHOLDER
    # The notification URL is config, not a secret — operators must be
    # able to read it back to confirm it matches the Square dashboard.
    assert "square_notification_url" not in {
        k for k, v in got.items() if v == SECRET_PLACEHOLDER
    }
