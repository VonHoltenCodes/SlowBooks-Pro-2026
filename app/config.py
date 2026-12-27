# ============================================================================
# App configuration — everything comes from .env / environment variables.
# ============================================================================

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
# Desktop installs keep .env in the per-user data area (the install dir is
# read-only); the launcher passes its location via SLOWBOOKS_ENV_FILE.
load_dotenv(os.getenv("SLOWBOOKS_ENV_FILE") or BASE_DIR / ".env")

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://bookkeeper:bookkeeper@localhost:5432/bookkeeper"
)
APP_HOST = os.getenv("APP_HOST", "0.0.0.0")
APP_PORT = int(os.getenv("APP_PORT", "3001"))
APP_DEBUG = os.getenv("APP_DEBUG", "false").lower() == "true"


def server_edition_switch(env=None) -> bool:
    """SLOWBOOKS_SERVER_EDITION=1: a Server Edition host serving plain HTTP on
    its office network (#812). It lets the app start without HTTPS, and that
    is all: debug stays off and every other production check still runs.
    The launcher's --serve-lan writes it; APP_DEBUG=true used to stand in."""
    env = env if env is not None else os.environ
    return (env.get("SLOWBOOKS_SERVER_EDITION") or "").strip().lower() in (
        "1",
        "true",
    )


SERVER_EDITION = server_edition_switch()

# ---- HTTPS / Transport Security ----
# FORCE_HTTPS=true enables app-level HTTPS redirect + Strict-Transport-Security.
# Defaults to True in production (APP_DEBUG=false). Set to False only when you
# know a proxy in front already terminates TLS and you do NOT want the app to
# 308-redirect plain HTTP (e.g. health-check probes from inside a VPC). A
# Server Edition host (SLOWBOOKS_SERVER_EDITION=1) serves plain HTTP on the
# office network, so it defaults to False there too (#812).
FORCE_HTTPS = (
    os.getenv("FORCE_HTTPS", "false" if APP_DEBUG or SERVER_EDITION else "true").lower()
    == "true"
)
# Two years is the HSTS preload-list minimum (and the value most browsers cache).
HSTS_MAX_AGE = int(os.getenv("HSTS_MAX_AGE", "63072000"))

# ---- Session idle timeout ----
# Sliding-window inactivity cap on the session cookie. The cookie itself has
# a 30-day hard expiry; this trims long-lived idle sessions on top of that.
# Set to 0 to disable (useful for local dev and the test harness).
SESSION_IDLE_TIMEOUT_SECONDS = int(
    os.getenv("SESSION_IDLE_TIMEOUT_SECONDS", "14400")  # 4 hours
)


def resolve_cors_origins(env: dict | None = None) -> list[str]:
    """Return the explicit CORS origin allowlist for the FastAPI app.

    Defaults to loopback-only so a fresh install cannot be hit cross-origin
    from arbitrary websites. Override with the CORS_ALLOW_ORIGINS env var
    (comma-separated) when the UI is served from a different trusted origin.
    """
    env = env if env is not None else os.environ
    explicit = (env.get("CORS_ALLOW_ORIGINS") or "").strip()
    if explicit:
        return [o.strip() for o in explicit.split(",") if o.strip()]
    port = str(env.get("APP_PORT", "3001")).strip() or "3001"
    return [f"http://localhost:{port}", f"http://127.0.0.1:{port}"]


CORS_ALLOW_ORIGINS = resolve_cors_origins()

# Company identity fields.
COMPANY_NAME = os.getenv("COMPANY_NAME", "My Company")
COMPANY_ADDRESS = os.getenv("COMPANY_ADDRESS", "")
COMPANY_PHONE = os.getenv("COMPANY_PHONE", "")
COMPANY_EMAIL = os.getenv("COMPANY_EMAIL", "")
DEFAULT_TERMS = os.getenv("DEFAULT_TERMS", "Net 30")
DEFAULT_TAX_RATE = float(os.getenv("DEFAULT_TAX_RATE", "0.0"))

# LedgerSync bank feed (app/services/ledgersync_service.py): the API the app
# reads from. Changed only to test against LedgerSync's sandbox.
LEDGERSYNC_API_URL = os.getenv(
    "LEDGERSYNC_API_URL", "https://api.ledgersyncappv2.com/v3"
)

# Secret used to derive the symmetric key that encrypts payroll PII at rest
# (employee bank routing/account numbers). MUST be overridden in production —
# the development default below is well-known and provides no real protection.
PAYROLL_ENCRYPTION_SECRET = os.getenv(
    "PAYROLL_ENCRYPTION_SECRET", "slowbooks-dev-payroll-key-change-me"
)

# Employer identifiers and rates used by payroll tax forms / state engines.
EMPLOYER_EIN = os.getenv("EMPLOYER_EIN", "")
EMPLOYER_STATE = os.getenv("EMPLOYER_STATE", "WA")
# State unemployment (SUTA) experience rate as a decimal, e.g. 0.012 for 1.2%.
SUTA_RATE = float(os.getenv("SUTA_RATE", "0.012"))
