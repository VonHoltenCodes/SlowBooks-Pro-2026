# SlowBooks Pro outgoing-email OAuth service for SMTP XOAUTH2.
#
# What it does: signs an administrator in with Google or Microsoft so SlowBooks
# Pro can send mail through the provider's SMTP server with XOAUTH2, keeps the
# sign-in alive, and reports status to the Settings, Email screen.
#
# Flows (a hand-written OAuth client; no msal, no google-auth, no authlib):
#   * Microsoft uses the device-code flow: a public client with no secret. The
#     user opens microsoft.com/devicelogin, types the shown code, and this app
#     polls the token endpoint until the user finishes.
#   * Google uses a "desktop app" client with PKCE. The user is sent to Google,
#     then pastes the redirect address back into the app. Nothing listens on
#     http://127.0.0.1:53682/; the address is only pasted, never fetched.
#
# Storage: only the refresh token and the Google client secret are stored,
# Fernet-encrypted through settings_service (ENCRYPTED_SETTINGS_KEYS). Access
# tokens live in memory only and are refreshed from the refresh token. A
# sign-in in progress keeps its client ID, tenant and secret in the encrypted
# pending record; they replace the saved ones only when it succeeds.
#
# Provider quirks (Microsoft's consumers authority, device-code polling
# answers, refresh-token rotation) checked against simonrob/email-oauth2-proxy
# (Apache-2.0); no code copied.

import base64
import hashlib
import json
import logging
import re
import secrets
import threading
import time
import urllib.parse

import httpx

logger = logging.getLogger(__name__)

PASSWORD = "password"
GOOGLE = "google"
MICROSOFT = "microsoft"
METHODS = (PASSWORD, GOOGLE, MICROSOFT)

PROVIDER_NAMES = {GOOGLE: "Google", MICROSOFT: "Microsoft"}

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GOOGLE_SCOPE = "https://mail.google.com/ openid email"
GOOGLE_REDIRECT = "http://127.0.0.1:53682/"
MS_SCOPE = "https://outlook.office.com/SMTP.Send offline_access openid email profile"
MS_DEVICE_LOGIN = "https://microsoft.com/devicelogin"
PENDING_SECONDS = 600  # a started sign-in is good for 10 minutes
KEEPALIVE_SECONDS = 7 * 24 * 3600
EARLY_REFRESH = 60  # refresh an access token with less than this left
HTTP_TIMEOUT = 20

# ---------------------------------------------------------------------------
# MAINTAINER: the SlowBooks Pro app registered in Microsoft Entra
# (multi-tenant + personal accounts, public client, no secret; see
# docs/maintainer-microsoft-app.md). This is its Application (client) ID.
# It is an identifier, not a secret. Every shipped copy signs in with it,
# so it is never changed and the registration is never deleted. Empty
# would mean every install registers its own app (the six-step wizard).
BUILTIN_MS_CLIENT_ID = "a03321cd-9768-4286-8284-c56a8dc0a2bd"
# ---------------------------------------------------------------------------

_CONSENT_CODES = frozenset(
    {"AADSTS65001", "AADSTS90094", "AADSTS900941", "AADSTS90099"}
)


def builtin_ms_client_id() -> str:
    """The maintainer's built-in Microsoft client ID, or ''."""
    return (BUILTIN_MS_CLIENT_ID or "").strip()


def ms_client_id(db) -> str:
    """The Microsoft client ID a sign-in uses: the admin's own, else the
    built-in one."""
    from app.services.settings_service import get_setting_raw

    return (get_setting_raw(db, K_CLIENT_ID) or "").strip() or builtin_ms_client_id()


# settings keys
K_METHOD = "email_auth"
K_CLIENT_ID = "email_oauth_client_id"
K_TENANT = "email_oauth_tenant"
K_SECRET = "email_oauth_client_secret"
K_REFRESH = "email_oauth_refresh_token"
K_ACCOUNT = "email_oauth_account"
K_CONNECTED = "email_oauth_connected_at"
K_REFRESHED = "email_oauth_refreshed_at"
K_PENDING = "email_oauth_pending"
SECRET_KEYS = (K_SECRET, K_REFRESH, K_PENDING)  # the ones that must be encrypted

_DEVICE_POLL_ERRORS = frozenset(
    {"authorization_pending", "slow_down", "expired_token", "authorization_declined"}
)

_GOOGLE_CLIENT_ID_RE = re.compile(
    r"^[0-9]{6,20}-[a-z0-9]{20,40}\.apps\.googleusercontent\.com$"
)
_MS_GUID_RE = re.compile(r"^[0-9a-fA-F]{8}-([0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}$")
_TENANT_DOMAIN_RE = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$")
_BARE_CODE_RE = re.compile(r"^[A-Za-z0-9/._~-]{10,512}$")
_AADSTS_RE = re.compile(r"AADSTS\d+")


def _int(value, default: int) -> int:
    """A provider's number, or the default when it is missing or not a
    whole number (a malformed answer never becomes a 500 or a 422)."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def ms_base(tenant: str) -> str:
    """Token/device endpoints for a Microsoft tenant."""
    if check_tenant(tenant) is not None:
        raise OAuthError("client", MICROSOFT)
    return f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0"


def smtp_host_for(provider: str, tenant: str = "") -> str:
    """SMTP host matching the provider (and the Microsoft tenant flavor)."""
    if provider == GOOGLE:
        return "smtp.gmail.com"
    if (tenant or "").lower() == "consumers":
        return "smtp-mail.outlook.com"
    return "smtp.office365.com"


# The only servers an access token is ever sent to, per provider: a Google
# token goes only to Google's server and a Microsoft token only to
# Microsoft's. A mail server changed through the generic settings Save
# cannot receive the token.
ALLOWED_SMTP_HOSTS = {
    GOOGLE: frozenset({"smtp.gmail.com"}),
    MICROSOFT: frozenset({"smtp.office365.com", "smtp-mail.outlook.com"}),
}


def host_allowed(host: str, method: str) -> bool:
    """Whether an access token from this sign-in method may be sent to this
    SMTP host."""
    allowed = ALLOWED_SMTP_HOSTS.get(method) or frozenset()
    return (host or "").strip().lower().rstrip(".") in allowed


class OAuthError(Exception):
    """A sign-in problem; sentence() is plain and never shows a secret."""

    def __init__(self, kind: str, provider: str = "", detail: str = "") -> None:
        super().__init__(kind)
        self.kind = kind
        self.provider = provider
        self.detail = detail

    def __str__(self) -> str:
        return self.sentence()

    def sentence(self) -> str:
        p = PROVIDER_NAMES.get(self.provider, "The provider")
        # the button that starts a sign-in on each wizard's last step
        start = {GOOGLE: "Sign in with Google", MICROSOFT: "Get my sign-in code"}.get(
            self.provider, "the sign-in button"
        )
        kind = self.kind
        if kind == "expired":
            return (
                f"The sign-in with {p} has expired or was withdrawn, so nothing "
                "was sent. An administrator opens Settings, Email and presses "
                "Sign in again."
            )
        if kind == "client":
            return (
                f"{p} did not accept the client ID or secret. Check them "
                "against the setup steps under Settings, Email, then sign in "
                "again."
            )
        if kind == "network":
            return (
                f"SlowBooks Pro could not reach {p}'s sign-in server. Check this "
                "computer's internet connection and try again; nothing was sent."
            )
        if kind == "denied":
            return (
                f"The sign-in was canceled at {p}, so nothing changed. Start "
                "again when you are ready."
            )
        if kind == "paste":
            return (
                "That is not the address Google showed. After you press Continue "
                "at Google, copy the whole address from the browser's address bar "
                "(it starts with http://127.0.0.1) and paste it here."
            )
        if kind == "state":
            return (
                "That address is from an earlier sign-in. Press Sign in with "
                "Google again and paste the new address."
            )
        if kind == "pending_expired":
            return (
                "The sign-in took longer than 10 minutes and its code expired. "
                f"Press {start} again for a new one."
            )
        if kind == "no_pending":
            return f"There is no sign-in waiting. Press {start} to begin."
        if kind == "not_connected":
            return (
                "Email is no longer set to sign in with Google or Microsoft, so "
                "nothing was sent. Check Settings, Email, then send again."
            )
        if kind == "smtp_auth_off":
            return (
                "Microsoft refused the send because Authenticated SMTP is turned "
                "off for this mailbox. In the Microsoft 365 admin center open "
                "Users, Active users, pick the mailbox, then Mail, Manage email "
                "apps, tick Authenticated SMTP and save. It can take up to an "
                "hour to apply."
            )
        if kind == "refused":
            return (
                f"{p} did not accept the saved sign-in. Press Sign in again "
                "under Settings, Email."
            )
        if kind == "needs_tls":
            return (
                "Signing in with Google or Microsoft needs STARTTLS. Turn on "
                "Use TLS under Settings, Email."
            )
        if kind == "host":
            return (
                f"Sign in with {p} only sends through {p}'s own mail server, and "
                "the server under Settings, Email was changed, so nothing was "
                "sent. An administrator opens Settings, Email and presses Sign in "
                "again."
            )
        if kind == "consent":
            return (
                "Your Microsoft 365 organization lets only an administrator "
                "approve SlowBooks Pro. An administrator opens the Entra admin "
                "center, Enterprise applications, SlowBooks Pro, Permissions, "
                "presses Grant admin consent, and then you press Sign in again."
            )
        return (
            f"{p} refused the sign-in. Try again; if it keeps happening, check "
            "the setup steps under Settings, Email."
        )


def check_client_id(provider: str, value: str) -> str | None:
    """None when the client ID fits the provider, else a plain sentence."""
    value = (value or "").strip()
    if provider == GOOGLE:
        if _GOOGLE_CLIENT_ID_RE.match(value):
            return None
        return (
            "A Google client ID ends in .apps.googleusercontent.com; copy it "
            "from the Clients page."
        )
    if _MS_GUID_RE.match(value):
        return None
    return (
        "A Microsoft Application (client) ID looks like "
        "00000000-0000-0000-0000-000000000000; copy it from the app's Overview "
        "page."
    )


def check_tenant(value: str) -> str | None:
    """None when the tenant is a GUID, a known keyword or a domain."""
    value = (value or "").strip().lower()
    if (
        _MS_GUID_RE.match(value)
        or value in ("organizations", "consumers", "common")
        or _TENANT_DOMAIN_RE.match(value)
    ):
        return None
    return (
        "The Directory (tenant) ID is on the app's Overview page under the "
        "client ID, or use consumers for an Outlook.com or Hotmail address."
    )


def check_client_secret(value: str) -> str | None:
    """None when the secret looks right, else a plain sentence."""
    value = value or ""
    if 10 <= len(value) <= 200 and not re.search(r"\s", value):
        return None
    return (
        "Paste the client secret from the Google client's page (it usually "
        "starts with GOCSPX-)."
    )


def pkce_pair() -> tuple[str, str]:
    """Return a PKCE (verifier, S256 challenge) pair."""
    verifier = secrets.token_urlsafe(64)[:96]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


def google_auth_url(
    client_id: str, state: str, challenge: str, login_hint: str = ""
) -> str:
    """Build the Google consent URL for a PKCE desktop-app flow."""
    params = {
        "client_id": client_id,
        "redirect_uri": GOOGLE_REDIRECT,
        "response_type": "code",
        "scope": GOOGLE_SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    if login_hint:
        params["login_hint"] = login_hint
    return GOOGLE_AUTH_URL + "?" + urllib.parse.urlencode(params)


def parse_pasted(text: str) -> tuple[str, str | None]:
    """Pull (code, state) out of a pasted redirect address or bare code."""
    text = (text or "").strip()
    if not text or len(text) > 4096:
        raise OAuthError("paste", GOOGLE)
    if "?" in text or text.startswith("http"):
        query = urllib.parse.urlparse(text).query
        params = urllib.parse.parse_qs(query, keep_blank_values=True)
    elif "code=" in text:
        params = urllib.parse.parse_qs(text, keep_blank_values=True)
    else:
        if _BARE_CODE_RE.fullmatch(text):
            return text, None
        raise OAuthError("paste", GOOGLE)
    error = (params.get("error") or [""])[0]
    if error == "access_denied":
        raise OAuthError("denied", GOOGLE)
    if error:
        raise OAuthError("other", GOOGLE, error[:40])
    code = (params.get("code") or [""])[0]
    if not code:
        raise OAuthError("paste", GOOGLE)
    state = params.get("state")
    if state and not state[0].isascii():
        raise OAuthError("paste", GOOGLE)
    return code, (state[0] if state else None)


def id_token_email(id_token: str) -> str:
    """Best-effort email from an ID token payload; never raises. Only a bare
    address comes back: at most 254 characters, exactly one '@', no whitespace
    or control characters, non-empty local and domain parts, and a '.' in the
    domain; anything else reads as no account."""
    try:
        parts = str(id_token or "").split(".")
        if len(parts) != 3:
            return ""
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload))
        if not isinstance(data, dict):
            return ""
        value = data.get("email") or data.get("preferred_username") or data.get("upn")
        if not isinstance(value, str):
            return ""
        if not value or len(value) > 254 or value.count("@") != 1:
            return ""
        local, _, domain = value.partition("@")
        if not local or not domain or "." not in domain:
            return ""
        if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value):
            return ""
        return value
    except Exception:
        return ""


def build_google_exchange(client_id: str, secret: str, code: str, verifier: str):
    """Token-exchange request for the Google authorization code."""
    return {
        "method": "POST",
        "url": GOOGLE_TOKEN_URL,
        "data": {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": client_id,
            "client_secret": secret,
            "redirect_uri": GOOGLE_REDIRECT,
            "code_verifier": verifier,
        },
    }


def build_ms_device_start(tenant: str, client_id: str):
    """Microsoft device-code start request."""
    return {
        "method": "POST",
        "url": ms_base(tenant) + "/devicecode",
        "data": {"client_id": client_id, "scope": MS_SCOPE},
    }


def build_ms_device_poll(tenant: str, client_id: str, device_code: str):
    """Microsoft device-code poll request."""
    return {
        "method": "POST",
        "url": ms_base(tenant) + "/token",
        "data": {
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
            "client_id": client_id,
            "device_code": device_code,
        },
    }


def build_refresh(
    provider: str,
    client_id: str,
    secret: str,
    tenant: str,
    refresh_token: str,
):
    """Refresh-token request; Microsoft rotates tokens and needs no secret."""
    if provider == GOOGLE:
        return {
            "method": "POST",
            "url": GOOGLE_TOKEN_URL,
            "data": {
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": client_id,
                "client_secret": secret,
            },
        }
    return {
        "method": "POST",
        "url": ms_base(tenant) + "/token",
        "data": {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
            "scope": MS_SCOPE,
        },
    }


def build_google_revoke(token: str):
    """Google token-revocation request."""
    return {"method": "POST", "url": GOOGLE_REVOKE_URL, "data": {"token": token}}


def _post(client, req: dict, provider: str) -> dict:
    """Send a built request; map failures to OAuthError without leaking data."""
    own = client is None
    if own:
        client = httpx.Client(timeout=HTTP_TIMEOUT)
    try:
        try:
            resp = client.request(
                req["method"],
                req["url"],
                data=req["data"],
                headers={"Accept": "application/json"},
            )
        except httpx.HTTPError as exc:
            raise OAuthError("network", provider) from exc
        try:
            body = resp.json()
        except Exception as exc:
            raise OAuthError("other", provider, "bad answer") from exc
        if not isinstance(body, dict):
            raise OAuthError("other", provider, "bad answer")
    finally:
        if own:
            client.close()
    error = body.get("error")
    if resp.status_code >= 400 or error is not None:
        if error in _DEVICE_POLL_ERRORS:
            return body
        if error == "invalid_grant":
            raise OAuthError("expired", provider)
        if error in ("invalid_client", "unauthorized_client"):
            raise OAuthError("client", provider)
        if error == "access_denied":
            raise OAuthError("denied", provider)
        detail = str(error if error is not None else resp.status_code)[:40]
        aadsts = ""
        if provider == MICROSOFT and error:
            match = _AADSTS_RE.search(str(body.get("error_description", "")))
            if match:
                aadsts = match.group(0)
                detail = f"{detail} {aadsts}"
        logger.debug(
            "email sign-in with %s failed: error %s%s",
            provider,
            error if error is not None else resp.status_code,
            f" ({aadsts})" if aadsts else "",
        )
        if aadsts in _CONSENT_CODES:
            raise OAuthError("consent", provider, aadsts)
        raise OAuthError("other", provider, detail)
    return body


_cache: dict[tuple[str, str], tuple[str, float]] = {}
_lock = threading.Lock()  # {(company_key, account): (access_token, expires_at)}
_company_locks: dict[str, threading.Lock] = {}


def _lock_for(company_key: str) -> threading.Lock:
    """The one lock guarding a company's check-refresh-store sequence."""
    with _lock:
        lock = _company_locks.get(company_key)
        if lock is None:
            lock = _company_locks[company_key] = threading.Lock()
        return lock


def forget(company_key: str | None = None) -> None:
    """Drop cached access tokens: all companies, or just one."""
    with _lock:
        if company_key is None:
            _cache.clear()
            return
        for key in [key for key in _cache if key[0] == company_key]:
            del _cache[key]


def start(
    db,
    provider: str,
    client_id: str,
    client_secret: str = "",
    tenant: str = "",
    login_hint: str = "",
    client=None,
    now=time.time,
) -> dict:
    """Begin a sign-in; return what the user must do (URL or device code)."""
    from app.services.settings_service import get_setting_raw, set_setting

    if provider not in (GOOGLE, MICROSOFT):
        raise ValueError("provider must be google or microsoft")
    use_builtin = provider == MICROSOFT and not (client_id or "").strip()
    if use_builtin:
        client_id = builtin_ms_client_id()
        if not client_id:
            raise ValueError(check_client_id(MICROSOFT, ""))
    problem = check_client_id(provider, client_id)
    if problem:
        raise ValueError(problem)
    if provider == MICROSOFT:
        tenant = (tenant or "organizations").strip().lower()
        problem = check_tenant(tenant)
        if problem:
            raise ValueError(problem)
    else:
        if client_secret:
            problem = check_client_secret(client_secret)
            if problem:
                raise ValueError(problem)
        saved_secret = get_setting_raw(db, K_SECRET) or ""
        carried = "" if client_secret else _carried_secret(db, client_id)
        if not client_secret and not carried and not saved_secret:
            raise ValueError(check_client_secret(""))

    # The new client ID, tenant and secret travel in the encrypted pending
    # record and reach the settings only when the sign-in succeeds
    # (_connected), so starting and then abandoning a sign-in never touches
    # a connection that is working.
    details = {"client_id": "" if use_builtin else client_id}
    if provider == MICROSOFT:
        details["tenant"] = tenant
    else:
        details["secret"] = client_secret or carried

    if provider == MICROSOFT:
        body = _post(client, build_ms_device_start(tenant, client_id), MICROSOFT)
        if not body.get("device_code"):
            raise OAuthError("other", MICROSOFT, "no device code")
        pending = {
            "provider": MICROSOFT,
            "device_code": body["device_code"],
            "interval": max(5, min(60, _int(body.get("interval"), 5))),
            "expires_at": now() + _int(body.get("expires_in"), 900),
            "next_poll": now(),
            **details,
        }
        set_setting(db, K_PENDING, json.dumps(pending))
        db.commit()
        return {
            "provider": MICROSOFT,
            "user_code": body.get("user_code", ""),
            "verification_uri": body.get("verification_uri", MS_DEVICE_LOGIN),
            "expires_in": _int(body.get("expires_in"), 900),
            "interval": pending["interval"],
        }

    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(24)
    pending = {
        "provider": GOOGLE,
        "state": state,
        "verifier": verifier,
        "expires_at": now() + PENDING_SECONDS,
        **details,
    }
    set_setting(db, K_PENDING, json.dumps(pending))
    db.commit()
    return {
        "provider": GOOGLE,
        "auth_url": google_auth_url(client_id, state, challenge, login_hint),
        "redirect": GOOGLE_REDIRECT,
        "expires_in": PENDING_SECONDS,
    }


def _carried_secret(db, client_id: str) -> str:
    """The secret typed for an earlier, unfinished Google sign-in with the
    same client ID, so pressing Start again needs no retyping; else ''."""
    from app.services.settings_service import get_setting_raw

    try:
        raw = get_setting_raw(db, K_PENDING)
        old = json.loads(raw) if raw else None
    except Exception:
        return ""
    if (
        isinstance(old, dict)
        and old.get("provider") == GOOGLE
        and old.get("client_id") == client_id
        and isinstance(old.get("secret"), str)
    ):
        return old["secret"]
    return ""


def _pending_client_id(db, provider: str, pending: dict) -> str:
    """The client ID a pending sign-in was started with ('' for the built-in
    Microsoft app); a record from before the ID traveled in it reads the
    saved setting."""
    from app.services.settings_service import get_setting_raw

    if "client_id" in pending:
        value = str(pending.get("client_id") or "").strip()
    else:
        value = (get_setting_raw(db, K_CLIENT_ID) or "").strip()
    if provider == MICROSOFT and not value:
        return builtin_ms_client_id()
    return value


def _pending_tenant(db, pending: dict) -> str:
    """The Microsoft tenant a pending sign-in was started with."""
    from app.services.settings_service import get_setting_raw

    if pending.get("tenant"):
        return str(pending["tenant"]).lower()
    return (get_setting_raw(db, K_TENANT) or "organizations").lower()


def _pending_secret(db, pending: dict) -> str:
    """The Google client secret a pending sign-in uses: the one typed for
    it, else the saved one."""
    from app.services.settings_service import get_setting_raw

    return str(pending.get("secret") or "") or (get_setting_raw(db, K_SECRET) or "")


def _pending(db, provider: str, now) -> dict:
    """Load the pending sign-in for provider, or raise."""
    from app.services.settings_service import get_setting_raw, set_setting

    raw = get_setting_raw(db, K_PENDING)
    try:
        pending = json.loads(raw) if raw else None
    except Exception:
        pending = None
    if not isinstance(pending, dict) or pending.get("provider") != provider:
        raise OAuthError("no_pending", provider)
    try:
        expires_at = float(pending.get("expires_at", 0))
    except (TypeError, ValueError):
        expires_at = 0
    if now() >= expires_at:
        set_setting(db, K_PENDING, "")
        db.commit()
        raise OAuthError("pending_expired", provider)
    return pending


def _connected(
    db, provider: str, tokens: dict, now, company_key: str, pending=None
) -> dict:
    """Store the refresh token and settings after a successful sign-in.
    The client ID, tenant and secret the sign-in was started with (carried
    in the pending record) are saved here, and only here."""
    from app.services.settings_service import get_setting_raw, set_setting

    refresh = tokens.get("refresh_token")
    if not refresh:
        raise OAuthError("other", provider, "no refresh token")
    account = id_token_email(tokens.get("id_token", ""))
    if not account:
        raise OAuthError("other", provider, "no account")
    pending = pending if isinstance(pending, dict) else {}
    tenant = (get_setting_raw(db, K_TENANT) or "").lower()
    if "client_id" in pending:
        set_setting(db, K_CLIENT_ID, str(pending.get("client_id") or ""))
    if provider == MICROSOFT and pending.get("tenant"):
        tenant = str(pending["tenant"]).lower()
        set_setting(db, K_TENANT, tenant)
    if provider == GOOGLE and pending.get("secret"):
        set_setting(db, K_SECRET, str(pending["secret"]))
    set_setting(db, K_REFRESH, refresh)
    set_setting(db, K_ACCOUNT, account)
    set_setting(db, K_CONNECTED, str(int(now())))
    set_setting(db, K_REFRESHED, str(int(now())))
    set_setting(db, K_METHOD, provider)
    set_setting(db, "smtp_host", smtp_host_for(provider, tenant))
    set_setting(db, "smtp_port", "587")
    set_setting(db, "smtp_use_tls", "true")
    # The From address follows the sign-in when it is empty or is still the
    # address the last sign-in or username put there: the provider refuses
    # mail sent as a mailbox other than the one signed in. A From address
    # the user chose (an alias of the mailbox, say) is left alone.
    previous_user = (get_setting_raw(db, "smtp_user") or "").strip().lower()
    from_email = (get_setting_raw(db, "smtp_from_email") or "").strip()
    set_setting(db, "smtp_user", account)
    from_email_set = False
    if not from_email or from_email.lower() == previous_user:
        set_setting(db, "smtp_from_email", account)
        from_email_set = from_email != account
        from_email = account
    set_setting(db, K_PENDING, "")
    db.commit()
    forget(company_key)
    if tokens.get("access_token"):
        with _lock:
            _cache[(company_key, account)] = (
                tokens.get("access_token", ""),
                now() + _int(tokens.get("expires_in"), 3600),
            )
    # The Settings page puts the From address in its box only when this
    # sign-in changed it; an address the user chose stays theirs.
    return {
        "connected": True,
        "provider": provider,
        "account": account,
        "from_email": from_email,
        "from_email_set": from_email_set,
    }


def finish_google(
    db, pasted: str, company_key: str = "", client=None, now=time.time
) -> dict:
    """Finish a Google sign-in from a pasted redirect address."""
    code, state = parse_pasted(pasted)
    pending = _pending(db, GOOGLE, now)
    if not state or not secrets.compare_digest(
        state.encode("utf-8"), str(pending["state"]).encode("utf-8")
    ):
        raise OAuthError("state", GOOGLE)
    client_id = _pending_client_id(db, GOOGLE, pending)
    secret = _pending_secret(db, pending)
    tokens = _post(
        client,
        build_google_exchange(client_id, secret, code, pending["verifier"]),
        GOOGLE,
    )
    return _connected(db, GOOGLE, tokens, now, company_key, pending)


def poll_microsoft(db, company_key: str = "", client=None, now=time.time) -> dict:
    """Poll Microsoft for a device-code sign-in; wait between polls."""
    pending = _pending(db, MICROSOFT, now)
    if now() < float(pending.get("next_poll", 0)):
        return {"status": "waiting"}
    client_id = _pending_client_id(db, MICROSOFT, pending)
    tenant = _pending_tenant(db, pending)
    body = _post(
        client,
        build_ms_device_poll(tenant, client_id, pending["device_code"]),
        MICROSOFT,
    )
    # Microsoft's answer took a moment, and a Cancel (or a new start) may
    # have landed in it: the sign-in read above is the one to act on only
    # if it is still the one saved (2.33.0 gate NEW-297, a cancelled
    # sign-in written back by the check-in that was in flight).
    with _lock_for(company_key):
        _still_pending(db, pending, now)
        return _poll_answer(db, body, pending, now, company_key)


def _still_pending(db, pending: dict, now) -> None:
    """Raise unless the saved pending sign-in is still this one."""
    db.commit()  # nothing is unsaved here; this ends the stale read
    db.expire_all()
    saved = _pending(db, MICROSOFT, now)
    if saved.get("device_code") != pending.get("device_code"):
        raise OAuthError("no_pending", MICROSOFT)


def _poll_answer(db, body: dict, pending: dict, now, company_key: str) -> dict:
    from app.services.settings_service import set_setting

    error = body.get("error", "")
    if error == "authorization_pending":
        pending["next_poll"] = now() + _int(pending.get("interval"), 5)
        set_setting(db, K_PENDING, json.dumps(pending))
        db.commit()
        return {"status": "waiting"}
    if error == "slow_down":
        pending["interval"] = min(60, _int(pending.get("interval"), 5) + 5)
        pending["next_poll"] = now() + int(pending["interval"])
        set_setting(db, K_PENDING, json.dumps(pending))
        db.commit()
        return {"status": "waiting"}
    if error == "expired_token":
        set_setting(db, K_PENDING, "")
        db.commit()
        raise OAuthError("pending_expired", MICROSOFT)
    if error == "authorization_declined":
        set_setting(db, K_PENDING, "")
        db.commit()
        raise OAuthError("denied", MICROSOFT)
    return {
        "status": "connected",
        **_connected(db, MICROSOFT, body, now, company_key, pending),
    }


def cancel(db, company_key: str = "") -> None:
    """Drop a sign-in that was started and not finished. Under the
    company's lock, so a check-in in flight cannot write it back."""
    from app.services.settings_service import set_setting

    with _lock_for(company_key):
        set_setting(db, K_PENDING, "")
        db.commit()


def _refresh_exchange(db, client, method, client_id, secret, tenant, refresh):
    """Trade the refresh token for an access token; return (answer, the
    refresh token used). Retries once when another worker rotated the
    stored token in the meantime."""
    from app.services.settings_service import get_setting_raw

    try:
        body = _post(
            client,
            build_refresh(method, client_id, secret, tenant, refresh),
            method,
        )
    except OAuthError as exc:
        if exc.kind != "expired":
            raise
        db.expire_all()
        fresh = get_setting_raw(db, K_REFRESH) or ""
        if not fresh or fresh == refresh:
            raise
        body = _post(
            client,
            build_refresh(method, client_id, secret, tenant, fresh),
            method,
        )
        refresh = fresh
    if not body.get("access_token"):
        raise OAuthError("other", method, "no token")
    return body, refresh


def _set_quietly(db, key: str, value: str) -> None:
    """Write a setting that already exists without an audit-log row (the
    ORM hook that writes those rows never sees a Core UPDATE). Only for the
    routine bookkeeping of a token refresh; a missing row is written the
    usual way."""
    from sqlalchemy import update

    from app.models.settings import Settings
    from app.services.settings_service import (
        ENCRYPTED_SETTINGS_KEYS,
        encrypt_value,
        is_encrypted,
        set_setting,
    )

    stored = value
    if key in ENCRYPTED_SETTINGS_KEYS and value and not is_encrypted(value):
        stored = encrypt_value(value)
    done = db.execute(
        update(Settings)
        .where(Settings.key == key)
        .values(value=stored)
        .execution_options(synchronize_session="fetch")
    )
    if not done.rowcount:
        set_setting(db, key, value)


# Refresh failures that end the sign-in until an administrator signs in
# again; each leaves one audit-log row. A network failure does not.
_LOGGED_FAILURES = frozenset({"expired", "client", "consent", "denied"})


def _log_failure(db, method: str, kind: str) -> None:
    """One audit-log row for a refresh the provider refused for good. It
    names the provider and the reason, never a token or secret, and a
    failure to write it never hides the sign-in error."""
    if kind not in _LOGGED_FAILURES:
        return
    from app.services.audit import log_event

    try:
        log_event(
            db,
            table_name="settings",
            record_id=0,
            action="FAILED",
            new_values={
                "email_sign_in": PROVIDER_NAMES.get(method, method),
                "reason": kind,
            },
            source="email_sign_in",
        )
        db.commit()
    except Exception:
        db.rollback()


def access_token(db, company_key: str = "", client=None, now=time.time):
    """Return (account, access_token), refreshing in memory as needed."""
    from app.services.settings_service import get_setting_raw

    method = get_setting_raw(db, K_METHOD)
    if method not in (GOOGLE, MICROSOFT):
        raise OAuthError("not_connected", "")
    account = get_setting_raw(db, K_ACCOUNT) or ""
    with _lock:
        cached = _cache.get((company_key, account))
        if cached and cached[1] - now() > EARLY_REFRESH:
            return account, cached[0]
    with _lock_for(company_key):
        with _lock:
            cached = _cache.get((company_key, account))
            if cached and cached[1] - now() > EARLY_REFRESH:
                return account, cached[0]
        refresh = get_setting_raw(db, K_REFRESH) or ""
        if not refresh:
            raise OAuthError("expired", method)
        client_id = (
            ms_client_id(db)
            if method == MICROSOFT
            else get_setting_raw(db, K_CLIENT_ID) or ""
        )
        secret = get_setting_raw(db, K_SECRET) or ""
        tenant = (get_setting_raw(db, K_TENANT) or "").lower()
        try:
            body, refresh = _refresh_exchange(
                db, client, method, client_id, secret, tenant, refresh
            )
        except OAuthError as exc:
            _log_failure(db, method, exc.kind)
            raise
        token = body["access_token"]
        # A routine refresh is no event for the audit log: the rotated
        # refresh token and the time are written without an audit row.
        new_refresh = body.get("refresh_token")
        if new_refresh and new_refresh != refresh:
            _set_quietly(db, K_REFRESH, new_refresh)
        _set_quietly(db, K_REFRESHED, str(int(now())))
        db.commit()
        with _lock:
            _cache[(company_key, account)] = (
                token,
                now() + _int(body.get("expires_in"), 3600),
            )
        return account, token


def keepalive_due(db, now=time.time) -> bool:
    """True when the access token should be refreshed proactively."""
    from app.services.settings_service import get_setting_raw

    method = get_setting_raw(db, K_METHOD)
    if method not in (GOOGLE, MICROSOFT):
        return False
    if not (get_setting_raw(db, K_REFRESH) or ""):
        return False
    last = _int(get_setting_raw(db, K_REFRESHED), 0)
    return now() - last >= KEEPALIVE_SECONDS


def keep_alive(db, company_key: str = "", client=None, now=time.time) -> bool:
    """Refresh proactively if due; False when nothing was due."""
    if not keepalive_due(db, now):
        return False
    db.expire_all()
    if not keepalive_due(db, now):
        return False
    forget(company_key)
    access_token(db, company_key, client, now)
    return True


def disconnect(db, company_key: str = "", client=None) -> None:
    """Forget the sign-in; keep client id, tenant and secret for next time."""
    from app.services.settings_service import get_setting_raw, set_setting

    method = get_setting_raw(db, K_METHOD)
    # A Save can switch the method back to the password and keep the
    # sign-in, so the saved client ID says whose token this is: a Google
    # token is revoked at Google either way, and never sent anywhere else.
    saved_id = (get_setting_raw(db, K_CLIENT_ID) or "").strip()
    google_token = method == GOOGLE or (
        method not in (GOOGLE, MICROSOFT) and check_client_id(GOOGLE, saved_id) is None
    )
    if google_token:
        token = get_setting_raw(db, K_REFRESH) or ""
        if token:
            try:
                _post(client, build_google_revoke(token), GOOGLE)
            except OAuthError:
                pass
    # Microsoft has no refresh-token revocation endpoint for this client
    # type; the setup guide explains how to revoke the app's access in
    # the Microsoft account or Entra portal.
    for key in (K_REFRESH, K_ACCOUNT, K_CONNECTED, K_REFRESHED, K_PENDING):
        set_setting(db, key, "")
    set_setting(db, K_METHOD, PASSWORD)
    db.commit()
    forget(company_key)


def status(db) -> dict:
    """Safe summary of the current sign-in; never returns secrets."""
    from app.services.settings_service import get_setting_raw

    method = get_setting_raw(db, K_METHOD) or PASSWORD
    account = get_setting_raw(db, K_ACCOUNT) or ""
    refresh = get_setting_raw(db, K_REFRESH) or ""
    pending = ""
    try:
        raw = get_setting_raw(db, K_PENDING)
        data = json.loads(raw) if raw else None
        if isinstance(data, dict) and data.get("provider") in (GOOGLE, MICROSOFT):
            if float(data.get("expires_at", 0)) > time.time():
                pending = data["provider"]
    except Exception:
        pending = ""
    return {
        "method": method,
        "provider": method if method in (GOOGLE, MICROSOFT) else "",
        # connected: a sign-in is saved AND is the method mail is sent with;
        # signed_in: a sign-in is saved, in use or not (a Save can switch
        # back to the password and keep it until Disconnect)
        "connected": bool(refresh and account) and method in (GOOGLE, MICROSOFT),
        "signed_in": bool(refresh and account),
        "account": account,
        "connected_at": get_setting_raw(db, K_CONNECTED) or "",
        "client_id": get_setting_raw(db, K_CLIENT_ID) or "",
        "tenant": get_setting_raw(db, K_TENANT) or "",
        "has_client_secret": bool(get_setting_raw(db, K_SECRET)),
        "pending": pending,
        "redirect": GOOGLE_REDIRECT,
        "builtin_ms": bool(builtin_ms_client_id()),
        "ms_builtin_in_use": method == MICROSOFT
        and not (get_setting_raw(db, K_CLIENT_ID) or "").strip()
        and bool(builtin_ms_client_id()),
    }


def xoauth2_string(user: str, token: str) -> str:
    """The XOAUTH2 SASL response string for smtplib."""
    return "user=" + user + "\x01auth=Bearer " + token + "\x01\x01"


class XOAuth2:
    """smtplib challenge callable: one answer, then silence."""

    def __init__(self, user: str, token: str) -> None:
        self._user = user
        self._token = token
        self._used = False

    def __call__(self, challenge=None) -> str:
        if self._used:
            return ""
        self._used = True
        return xoauth2_string(self._user, self._token)

    def __repr__(self) -> str:
        return "XOAuth2(<redacted>)"
