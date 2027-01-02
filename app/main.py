# ============================================================================
# SlowBooks Pro — "It's like QuickBooks, but we own the source code"
# An independent, from-scratch replacement for Intuit QuickBooks Pro 2003.
# No Intuit source code or binaries were decompiled, disassembled, or used.
# Everything derives from published SDK documentation (QBFC 5.0, qbXML 4.0),
# IIF files exported by our own licensed copy, and 14 years of using the
# product as a paying customer. Intuit's activation servers have been dead
# since ~2017; the hard drive with our licensed copy died in 2024. We just
# want to print invoices.
# ============================================================================

import functools
import logging
import math
import os
import re as _re
import time as _time
import typing
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.httpsredirect import HTTPSRedirectMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
)
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.sessions import SessionMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import DataError

from app.services.control_accounts import MissingControlAccount
from app.services.dimensions import class_ids_checked
from app.services.rate_limit import limiter
from app.services.terminology import AsWritten

from app.routes import (
    dashboard,
    accounts,
    customers,
    customers_past,
    vendors,
    items,
    inventory_adjustments,
    invoices,
    estimates,
    payments,
    sales_receipts,
    banking,
    reports,
    settings,
    iif,
)

# Phase 1: Foundation
from app.routes import audit, search
from app.routes import activity as activity_routes
from app.routes import email_log as email_log_routes

# Phase 2: Accounts Payable
from app.routes import purchase_orders, bills, bill_payments, credit_memos
from app.routes import vendor_credits

# Phase 3: Productivity
from app.routes import recurring, batch_payments, memorized
from app.routes import automatic_emails as automatic_emails_routes
from app.routes import collections as collections_routes

# Phase 4: Communication & Export
from app.routes import csv as csv_routes
from app.routes import uploads

# Phase 5: Advanced Integration
from app.routes import bank_import, ledgersync, simplefin, mercury, tax, backups
from app.routes import company_file as company_file_routes
from app.routes import accountants_copy as accountants_copy_routes
from app.routes import reclassify as reclassify_routes
from app.routes import users as users_routes
from app.routes import api_tokens as api_tokens_routes
from app.routes import packs as packs_routes
from app.routes import switchboard as switchboard_routes
from app.routes import whoami as whoami_routes
from app.routes import classes as classes_routes
from app.routes import jobs as jobs_routes
from app.routes import preferences as preferences_routes
from app.routes import cost_codes as cost_codes_routes
from app.routes import cost_categories as cost_categories_routes
from app.routes import job_costing as job_costing_routes
from app.routes import nonprofit as nonprofit_routes
from app.routes import construction as construction_routes
from app.routes import trade_packages as trade_packages_routes
from app.routes import change_orders as change_orders_routes
from app.routes import field_tickets as field_tickets_routes
from app.routes import billing_schedules as billing_schedules_routes
from app.routes import leases as leases_routes
from app.routes import pay_applications as pay_applications_routes
from app.routes import lien_waivers as lien_waivers_routes
from app.routes import incoming_lien_waivers as incoming_lien_waivers_routes
from app.routes import donors as donors_routes
from app.routes import in_kind as in_kind_routes
from app.routes import fx as fx_routes
from app.routes import fixed_assets as fixed_assets_routes
from app.routes import migration as migration_routes
from app.routes import opening_balances as opening_balances_routes

# Phase 6: Ambitious
from app.routes import companies, employees, payroll

# Phase 7: Online Payments
from app.routes import provider_payments, public, stripe_invoicing

# Phase 9: Forum Bug Fixes & Missing Features
from app.routes import journal, deposits, cc_charges, checks, expenses, transfers

# Phase 10: Quick Wins + Medium Effort Features
from app.routes import bank_rules, budgets, attachments, email_templates
from app.routes import invoice_messages as invoice_messages_routes
from app.routes import print_tokens as print_tokens_routes
from app.routes import payment_terms as payment_terms_routes

# Phase 9: Analytics (real-time business intelligence)
from app.routes import analytics

# Phase 9.7: Single-user authentication
from app.routes import auth as auth_routes
from app.routes import oidc as oidc_routes
from app.routes import firm as firm_routes
from app.routes import firm_companies as firm_companies_routes
from app.routes import firm_conversion as firm_conversion_routes

# System info + update check (desktop installs)
from app.routes import office_serving as office_serving_routes
from app.routes import system as system_routes

# In-app "Contact support": read-only diagnostics for the mailto form
from app.routes import support as support_routes

# Phase 11: Inventory tracking + drill-down reports + saved reports
from app.routes import saved_reports

# Tier 1: Full payroll / HR system (onboarding, time entries, PTO)
from app.routes import time_entries, pto, tax_forms

# Tier 2: garnishments + the benefits engine
from app.routes import deductions, benefits
from app.routes import union_payroll as union_payroll_routes
from app.routes import union_labor_rate as union_labor_rate_routes
from app.routes import local_tax as local_tax_routes
from app.routes import certified_payroll as certified_payroll_routes
from app.routes import brokerage as brokerage_routes

# Tier 3: HR admin + employee self-service portal
from app.routes import onboarding, portal
from app.routes import document_audit as document_audit_routes
from app.routes import reseller_permits as reseller_permits_routes

# Tier 2: Receipt / document intake — local OCR (docs/design/receipt-intake.md)
from app.routes import ocr as ocr_routes
from app.services.auth import get_session_secret
from app.services.auth import (
    signed_in_before_this_start as _signed_in_before_this_start,
    signed_in_to_another_company as _signed_in_to_another_company,
    check_session_user as _check_session_user,
    SESSION_VERSION_KEY as _SESSION_VERSION_KEY,
    SESSION_PAYROLL_KEY as _SESSION_PAYROLL_KEY,
    ANOTHER_COMPANY_MESSAGE as _ANOTHER_COMPANY_MESSAGE,
    IDLE_EXPIRED_MESSAGE as _IDLE_EXPIRED_MESSAGE,
    RESTARTED_MESSAGE as _RESTARTED_MESSAGE,
    SESSION_ENDED_MESSAGE as _SESSION_ENDED_MESSAGE,
    RESTORED_MESSAGE as _RESTORED_MESSAGE,
    RESTORING_MESSAGE as _RESTORING_MESSAGE,
    end_sign_in_keeping_company as _end_sign_in_keeping_company,
)

from app import PRODUCT_NAME, __version__
from app.config import (
    CORS_ALLOW_ORIGINS,
    FORCE_HTTPS,
    HSTS_MAX_AGE,
    SESSION_IDLE_TIMEOUT_SECONDS,
    server_edition_switch,
)
from app.database import SessionLocal, Base, engine
from app.database import _served_company
from app.services.audit import register_audit_hooks
from app.services.request_context import acting_username as _acting_username
from app.services.request_context import acting_source as _acting_source
from app.services.request_context import import_source as _import_source
from app.services.request_context import pay_link_hidden as _pay_link_hidden
from app.services import donor_privacy as _donor_privacy
from app.services.request_context import (
    closing_date_password as _closing_date_password,
)
from app.services.closing_date import (
    PASSWORD_HEADER as _CLOSING_PASSWORD_HEADER,
    password_from_header as _closing_password_from_header,
)
from app.services import api_packs as _api_packs
from app.services import quiet_meter as _quiet_meter
from app.services.settings_service import (
    ENCRYPTED_SETTINGS_KEYS as _ENCRYPTED_SETTINGS_KEYS,
)
from app.services import access_log as _access_log  # noqa: F401  (its filter)
from app.models.users import is_known_role
from app.routes._roles import (
    UNKNOWN_ROLE_HEADER,
    UNKNOWN_ROLE_REFUSAL,
    UNKNOWN_ROLE_TOKEN_REFUSAL,
)
from app.services.api_token_service import ADMIN_TOKEN_REFUSAL
from app.services.api_token_service import from_the_link_itself as _from_the_link
from app.services.api_token_service import is_link_label as _is_link_label
from app.services.api_token_service import resolve as _resolve_api_token
from app.services.served_companies import CompanyUnavailable, sentence_of
from app.services.local_templates import LocalTemplateError
from app.services.pdf_service import PdfEngineMissing

# An API token's request names the company it works in with this header
# (#358); a signed-in person's session carries its company instead.
_COMPANY_HEADER = "X-SlowBooks-Company"
# ...and every answer to a token says which company's books it came from,
# so a client holding tokens for several companies can check it was
# answered from the one it asked (the AI assistant connection does).
_COMPANY_SERVED_HEADER = "X-SlowBooks-Company-Served"
# A request with no sign-in whose company header this server cannot honor
# (repeated, blank, not a company file's name, or a company it does not
# serve now) is refused before its token is looked up, never answered from
# another company. The sentence names nothing: no one has signed in yet.
UNSERVED_COMPANY_REFUSAL = (
    "This server does not serve that company for this request. Nothing was done."
)
# A token is looked up only in the company its request names (#1296). On a
# server that keeps several companies, a token that matches nothing there is
# told so, and how to name the company. The sentence is the same whether the
# secret is a mistyped one or a real token of another company: no other
# company is searched, so the answer says nothing about any of them.
TOKEN_COMPANY_REFUSAL = (
    "Not authenticated. An API token works only in the company it was made "
    "in, and this server keeps more than one company: name the company with "
    "the X-SlowBooks-Company header, set to its company file as Settings, "
    "API Tokens shows it. Nothing was done."
)
# The AI assistant connection's tokens are used by this app's own line to
# itself, never by another program or from another computer: a copied
# connection file is no use anywhere else, and neither is a tunnel or a
# forward into this computer.
LINK_TOKEN_ADDRESS_REFUSAL = (
    "This token works only for the AI assistant connection on this computer. "
    "Nothing was done."
)
# An AI assistant's token whose maker is no longer an administrator of the
# company: nobody revoked it, and the sentence says what did happen.
MAKER_GONE_REFUSAL = (
    'The API token "{label}" stopped working because the administrator who made '
    "it is no longer an administrator of this company. Nothing was done. An "
    "administrator can make a new one under Settings, API Tokens."
)
REVOKED_REFUSAL = (
    'The API token "{label}" was revoked. '
    "Ask an administrator for a new one under Settings, API Tokens."
)
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "::ffff:127.0.0.1"})
# A 401 the gate gives a request's token (it matches nothing here, or it
# was turned off) carries this, so a program holding the token can tell it
# from a route's own 401 (a sign-in that failed, a webhook's signature) and
# stop using only a token the gate refused.
_TOKEN_REFUSED_HEADER = "X-SlowBooks-Token-Refused"


def _payroll_secret_problem(
    secret: str, is_real_db: bool, app_debug: bool
) -> str | None:
    """Why PAYROLL_ENCRYPTION_SECRET cannot protect this deployment's bank
    numbers, or None. The dev default is refused on any non-SQLite database
    and in production; so is an empty or short value (2.31.3: .env.example
    ships the line as `PAYROLL_ENCRYPTION_SECRET=`, which read as "" and
    passed the dev-default check, so a native install made from it encrypted
    with a key derived from nothing). SQLite in development is exempt from
    the empty check (the frozen app generates its own secret), but a typed
    value shorter than 16 characters is refused everywhere (2.31.3 gate)."""
    dev_key = "slowbooks-dev-payroll-key-change-me"
    if is_real_db and secret == dev_key:
        return (
            "FATAL: PAYROLL_ENCRYPTION_SECRET is the public dev default while "
            "connected to a non-SQLite database. All employee bank PII would be "
            "decryptable by anyone with the source code — even with APP_DEBUG=true. "
            "Set a unique, strong PAYROLL_ENCRYPTION_SECRET before deploying."
        )
    if (is_real_db or not app_debug) and len(secret or "") < 16:
        return (
            "FATAL: PAYROLL_ENCRYPTION_SECRET is empty or shorter than 16 "
            "characters. Employee bank account numbers would be encrypted with "
            "a key anyone can derive. Set it to the output of "
            "`openssl rand -base64 32` in .env before starting."
        )
    if secret and secret != dev_key and len(secret) < 16:
        # a value someone typed into .env, too short to protect anything:
        # refused on the desktop too (the launcher only generates a secret
        # when the line is empty or the placeholder)
        return (
            "FATAL: PAYROLL_ENCRYPTION_SECRET is shorter than 16 characters. "
            "Employee bank account numbers would be encrypted with a key anyone "
            "can guess. Set it to the output of `openssl rand -base64 32` in "
            ".env, or clear the line and the app makes one, before starting."
        )
    return None


def _run_startup_security_checks():
    """Fail hard on critical misconfigurations BEFORE touching the DB.

    Order matters: the env-var checks are cheap and don't need network
    I/O, so they run first. A misconfigured production deploy gets a
    clean error message instead of a Postgres connection traceback.
    """
    from app.config import APP_DEBUG, DATABASE_URL, PAYROLL_ENCRYPTION_SECRET

    _DEV_KEY = "slowbooks-dev-payroll-key-change-me"
    _is_real_db = not DATABASE_URL.startswith("sqlite")

    # UNCONDITIONAL guard (fires even under APP_DEBUG): the public dev
    # encryption key, or no key worth the name, must never protect data in
    # a real database. Without this, setting APP_DEBUG=true in production
    # "to debug an issue" would silently leave every employee's bank PII
    # decryptable with the key that ships in the source tree. SQLite
    # (dev/test) is exempt, so this never trips local development or the
    # test suite.
    problem = _payroll_secret_problem(PAYROLL_ENCRYPTION_SECRET, _is_real_db, APP_DEBUG)
    if problem:
        raise RuntimeError(problem)

    # A configured rate-limit storage that cannot be reached would otherwise
    # surface as a 500 on every rate-limited route (login first of all).
    _check_rate_limit_storage()

    if not APP_DEBUG:
        if PAYROLL_ENCRYPTION_SECRET == _DEV_KEY:
            raise RuntimeError(
                "FATAL: PAYROLL_ENCRYPTION_SECRET has not been set in production. "
                "All employee bank account data would be decryptable by anyone with the source code. "
                "Set a unique, strong PAYROLL_ENCRYPTION_SECRET env var before deploying."
            )

        # The single-host install: `docker compose up` puts Postgres on the
        # compose-internal bridge and serves the app on http://localhost.
        # Both transport guards below are about traffic leaving the host,
        # which that traffic never does — but the guards fired anyway, and
        # the documented Docker path has refused to start since they landed
        # (2.9.0 Linux gate). docker-compose.yml sets this flag and says so;
        # anyone exposing the stack beyond the host puts a TLS proxy in
        # front (docs/tls-proxy-setup.md), sets FORCE_HTTPS=true and drops
        # the flag. The encryption-key guards above are never relaxed.
        if os.environ.get("SLOWBOOKS_PRIVATE_NETWORK") == "1":
            logging.getLogger("app.main").warning(
                "SLOWBOOKS_PRIVATE_NETWORK=1: serving plain HTTP and a "
                "non-TLS database connection on the assumption that neither "
                "leaves this host. Do not expose this instance beyond the "
                "host without a TLS proxy (docs/tls-proxy-setup.md)."
            )
            _create_missing_tables()
            return

        if not DATABASE_URL.startswith("sqlite"):
            if "sslmode" not in DATABASE_URL and "ssl" not in DATABASE_URL.lower():
                raise RuntimeError(
                    "FATAL: DATABASE_URL does not specify TLS mode in production. "
                    "Unencrypted database connections leak sensitive financial and payroll data. "
                    "Add sslmode=require (or sslmode=verify-full for cert validation) to DATABASE_URL. "
                    "Example: postgresql://user:pass@host:5432/db?sslmode=require"
                )

        if not FORCE_HTTPS and server_edition_switch():
            # A Server Edition host (#812): the window's own build serving
            # an office network over plain HTTP, which docs/server-edition.md
            # says to keep on a trusted network. Only the HTTPS refusal is
            # waived; the key checks above and the database TLS check stay.
            logging.getLogger("app.main").warning(
                "SLOWBOOKS_SERVER_EDITION=1: serving plain HTTP to the local "
                "network. Keep this server on a trusted network; to reach it "
                "from outside, use a VPN (docs/server-edition.md)."
            )
        elif not FORCE_HTTPS:
            raise RuntimeError(
                "FATAL: FORCE_HTTPS=false in production. Plain-HTTP traffic leaks "
                "session cookies, portal tokens, and bank PII over the wire. Set "
                "FORCE_HTTPS=true (default in production) so the app redirects plain "
                "HTTP to HTTPS and emits HSTS. If terminating TLS at a proxy, the "
                "redirect becomes a no-op."
            )

        # Non-fatal: two proxy misconfigurations that silently weaken a
        # security control without any visible symptom. Only reached in
        # production (APP_DEBUG=false) and not on the SLOWBOOKS_PRIVATE_NETWORK
        # path above, which knowingly serves plain HTTP on a trusted host — so
        # the desktop app and local dev never see these warnings.
        _warn_on_proxy_misconfiguration()

    # Only after the cheap checks pass do we open a DB connection — and an
    # encrypted company file is not opened at all without its key (#290):
    # one sentence, before the migration guard or create_all can touch it.
    from app.services.company_file import refuse_a_locked_file

    refuse_a_locked_file()
    _refuse_a_database_behind_head()
    _create_missing_tables()


def _warn_on_proxy_misconfiguration() -> None:
    """Warn (never refuse) on two silent weakenings behind a reverse proxy.

    Both degrade a security control without any visible symptom — exactly the
    kind of thing that goes unnoticed for a year — but the app serves correctly
    either way, and failing hard would break existing deploys on upgrade.

    1. Client IP. uvicorn parses X-Forwarded-For but trusts it only from the
       addresses in --forwarded-allow-ips / FORWARDED_ALLOW_IPS (default
       127.0.0.1). A proxy in another container or pod has a different address,
       so the header is ignored and every request reports the PROXY's IP. That
       collapses the login rate limiter into one shared bucket for all users and
       writes the proxy's address into login_attempts and portal_accesses,
       making the audit trail useless for forensics. FORCE_HTTPS=true is the
       reliable signal here: it means TLS terminates somewhere (almost always a
       proxy, since the app serves plain HTTP), so an empty trust list is wrong.

    2. Rate-limit storage. In-process counters are per-worker and per-replica,
       so with APP_WORKERS>1 the effective limit is N times the configured one.
       Point RATE_LIMIT_STORAGE_URI at shared storage (e.g. redis://...).
    """
    from app.services.rate_limit import RATE_LIMIT_STORAGE_URI, _enabled

    log = logging.getLogger("uvicorn.error")

    if FORCE_HTTPS and not os.environ.get("FORWARDED_ALLOW_IPS", "").strip():
        log.warning(
            "FORWARDED_ALLOW_IPS is unset while FORCE_HTTPS is on, which implies "
            "TLS terminates at a proxy in front of the app. uvicorn trusts "
            "X-Forwarded-For only from 127.0.0.1, so a proxy in another "
            "container or pod makes every client IP read as the proxy's address: "
            "the login rate limiter degrades to one shared bucket for all users "
            "and login_attempts / portal_accesses lose forensic value. Set "
            "FORWARDED_ALLOW_IPS to your proxy's address or CIDR (never 0.0.0.0/0 "
            "or *, which lets any client forge its source IP)."
        )

    workers = int(os.environ.get("APP_WORKERS", "1") or "1")
    if _enabled and not RATE_LIMIT_STORAGE_URI and workers > 1:
        log.warning(
            "Rate limiting is on with APP_WORKERS=%d but RATE_LIMIT_STORAGE_URI "
            "is unset, so each worker keeps its own counters — every configured "
            "limit is effectively %dx looser (more still across replicas). Point "
            "RATE_LIMIT_STORAGE_URI at shared storage, e.g. redis://redis:6379/0.",
            workers,
            workers,
        )


def _check_rate_limit_storage() -> None:
    """Refuse to start when RATE_LIMIT_STORAGE_URI names storage that fails
    its health check. Unset (in-process memory) is never checked.

    slowapi builds the storage from the URI at import; a Redis that is down
    or mis-addressed only shows up when the first rate-limited request runs
    its counter, which turns every login into a 500. Fail once, loudly, here
    instead. The message names the scheme and host only — the URI may carry
    a password."""
    from urllib.parse import urlsplit

    from app.services.rate_limit import RATE_LIMIT_STORAGE_URI, limiter

    if not RATE_LIMIT_STORAGE_URI:
        return
    parts = urlsplit(RATE_LIMIT_STORAGE_URI)
    where = f"{parts.scheme}://{parts.hostname or ''}" + (
        f":{parts.port}" if parts.port else ""
    )
    try:
        healthy = limiter._storage.check()
    except Exception as exc:  # the limits backends wrap their own errors
        raise RuntimeError(
            f"FATAL: RATE_LIMIT_STORAGE_URI storage at {where} failed its "
            f"health check ({type(exc).__name__}: {exc}). Start the storage "
            "service, fix the URI, or unset RATE_LIMIT_STORAGE_URI for "
            "in-process counters (single worker only)."
        ) from exc
    if not healthy:
        raise RuntimeError(
            f"FATAL: RATE_LIMIT_STORAGE_URI storage at {where} is unreachable. "
            "Start the storage service, fix the URI, or unset "
            "RATE_LIMIT_STORAGE_URI for in-process counters (single worker only)."
        )


def _refuse_a_database_behind_head(target=None) -> None:
    """Refuse to start against a database the migrations have not reached.

    Issue #132, found by the macOS QA agent while gating 2.11.0.
    `_create_missing_tables()` runs `create_all()` on EVERY start. Point that
    at a database behind the migration head and it half-upgrades it: tables
    the new revision ADDS are created, tables it ALTERS are untouched, and
    `alembic_version` does not move. Alembic can then never run on that
    database again — the upgrade tries to create tables that already exist.

    The damage is silent at the moment it happens and loud much later, in a
    different session, as a start failure with no obvious cause.

    Neither shipped path reaches it: `desktop_launcher.py` runs
    `alembic upgrade head` before serving, and `docker-entrypoint.sh` runs it
    at line 21. A self-managed deployment that sets DATABASE_URL, runs
    uvicorn directly and treats migrations as a separate step is on exactly
    that path — and so is `--_serve`, which is how the agent met it.

    A database with no `alembic_version` at all is a NEW one and is allowed
    through: that is how a fresh company file and a fresh Docker volume both
    start.
    """
    from sqlalchemy import inspect as _inspect, text as _text

    # ``target``: another company a Server Edition server serves (#358),
    # checked the first time a session opens it
    checked = engine if target is None else target
    try:
        insp = _inspect(checked)
        if not insp.has_table("alembic_version"):
            return  # fresh database — create_all is how it gets built
        with checked.connect() as conn:
            row = conn.execute(_text("SELECT version_num FROM alembic_version")).first()
        current = row[0] if row else None
    except Exception:
        # A guard that cannot read the thing it guards must not pass it
        # silently. The agent's own version of this check had `except:
        # return`, which let a file through BY FAILING TO READ IT while it
        # was mid-copy. Say so and let the start proceed: refusing here
        # would turn any transient DB blip into a failure to boot.
        logging.getLogger(__name__).exception(
            "could not read alembic_version; skipping the migration-head check"
        )
        return

    if current is None:
        return

    # #769: a file from before 2.29.0 is not migrated by this build. Said in
    # one sentence, and recorded for the desktop launcher's wait, which
    # names it instead of a timeout.
    # W-186: one a newer SlowBooks Pro last opened, the same way, before
    # the head check below calls it a database "behind" this build.
    from app.services import migration_floor

    refused = migration_floor.refusal([current])
    if refused:
        if target is None:  # the company this server starts for
            from app.services import startup_progress

            startup_progress.refuse(refused)
        migration_floor.refuse(refused)

    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        root = Path(__file__).resolve().parent.parent
        cfg = Config(str(root / "alembic.ini"))
        cfg.set_main_option("script_location", str(root / "migrations"))
        head = ScriptDirectory.from_config(cfg).get_current_head()
    except Exception:
        logging.getLogger(__name__).exception(
            "could not determine the migration head; skipping the check"
        )
        return

    if head and current != head:
        # Two different situations, and only one of them is fixed by the
        # obvious command. An ORDINARY old file upgrades cleanly. A file a
        # server has already half-upgraded does NOT: the tables the pending
        # revisions create are already there, so the upgrade dies on
        # "already exists". Printing `alembic upgrade head` at someone in
        # that state is advice that fails — the same shape as #139's delete
        # error saying "deactivate it instead" when nothing could deactivate.
        from app.services.schema_repair import looks_half_upgraded

        if looks_half_upgraded(checked):
            # Name the path that exists on THIS install. Frozen bundles put
            # it under _internal/scripts; a checkout has it at scripts/.
            # Printing the repo path at a Server Edition operator who only
            # has the bundle is the defect #144 was about.
            from app.services.schema_repair import repair_command

            remedy = (
                "A server has already been started against this database "
                "while it was behind, so `alembic upgrade head` will fail on "
                "a table that already exists. Repair it with:\n"
                f"    {repair_command()} --database-url <url>\n"
                "which drops only the empty tables left behind and then "
                "upgrades. Take a copy first."
            )
        else:
            remedy = (
                "Run `alembic upgrade head` against it first. (The desktop "
                "app and the Docker entrypoint both do this for you; a "
                "self-managed deployment must run it as its own step.)"
            )
        raise RuntimeError(
            f"FATAL: this database is at migration '{current}' and this build "
            f"expects '{head}'. Starting anyway would create the new tables "
            f"without altering the existing ones and without moving the "
            f"revision, after which migrations could never run on it again. "
            f"{remedy}"
        )


def _create_missing_tables(target=None) -> None:
    """create_all for whatever the migrations do not cover — serialized.

    Under Docker the entrypoint starts uvicorn with two workers, and each
    worker runs this lifespan. Two concurrent create_all() calls on a
    fresh Postgres race on CREATE TYPE for the enums (`duplicate key
    value violates unique constraint "pg_type_typname_nsp_index"`): one
    worker dies, uvicorn stops the parent, the container restarts, and
    any client mid-request sees the connection dropped (2.9.0 Linux
    gate). A transaction-scoped advisory lock makes the second worker
    wait for the first; checkfirst then finds everything present.
    SQLite has one process and no enum types, so it takes the plain path.
    ``target`` is another company a Server Edition server serves (#358).
    """
    checked = engine if target is None else target
    if checked.dialect.name == "postgresql":
        from sqlalchemy import text

        with checked.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(7264013)"))
            Base.metadata.create_all(bind=conn)
        return
    Base.metadata.create_all(bind=checked)


def _start_up_failure(name: str, exc: Exception) -> None:
    from app.services.company_startup import log_failure

    log_failure(name, exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """App lifespan. Replaces the deprecated @app.on_event("startup") hook
    (removed in the Starlette 1.x line we pin). The security checks are the
    fail-hard production guard — keep them on the startup side of the yield
    so a misconfigured deploy never serves a single request."""
    _run_startup_security_checks()
    from app.services import oidc, served_companies as oidc_companies

    oidc.validate_server(FORCE_HTTPS, oidc_companies.enabled())
    try:
        from app.services.company_service import warn_if_manifest_missing

        warn_if_manifest_missing()
    except Exception as exc:  # a diagnostic, never a reason not to boot
        _start_up_failure("company list", exc)
    # Local templates (#1235): on, off, or a setting naming a folder that
    # cannot be used, said once. Never raises.
    from app.services import local_templates, pdf_service

    local_templates.report_at_startup(str(pdf_service.TEMPLATE_DIR))
    # Issue #119: say once, at boot, if this company's chart is missing an
    # account the posting code resolves by number. Before 2.10.1 the first
    # symptom was a document that looked saved and never reached the ledger;
    # now the posting refuses, and this is the warning that gets ahead of it.
    # A diagnostic, never fatal — refusing to boot would lock an operator out
    # of the very chart they need to repair.
    try:
        from app.services.control_accounts import missing as _missing_controls

        from app.services import firm_window as _firm_window

        _db = SessionLocal()
        try:
            # the window serving a firm starts on a file that is no company
            # and has no chart (app/services/firm_window.py)
            gaps = [] if _firm_window.on() else _missing_controls(_db)
        finally:
            _db.close()
        if gaps:
            logging.getLogger(__name__).warning(
                "chart of accounts is missing %d control account(s): %s — "
                "documents that need them will be refused (409) until they are "
                "restored with these exact numbers",
                len(gaps),
                ", ".join(f"{n} {name}" for n, name in gaps),
            )
    except Exception as exc:  # a diagnostic, never a reason not to boot
        _start_up_failure("control accounts check", exc)
    # What an upgrade or an older file left to bring up to date: each job on
    # its own, a failure logged by name, none of them a reason not to boot
    # (#1843). Server Edition's other companies get the same list when they
    # are opened (served_companies.open_engine).
    from app.services import company_startup

    company_startup.run(SessionLocal)
    # #605 (2.31.1 gate W-66): enter what is due when the app opens, and
    # once a day while it runs. A background task; the first request is
    # not kept waiting for a backlog, and the Memorized transactions page
    # says what was entered. Every way the app is served runs this
    # lifespan: the desktop launcher's --_serve child (desktop_launcher.py
    # _serve passes app.main.app to uvicorn), Server Edition and Docker.
    from app.services import scheduler as _scheduler

    _auto_enter = _scheduler.start()
    # Invoices sent through Stripe Invoicing: asked about every hour (#1692)
    from app.services import stripe_invoicing_schedule as _stripe_schedule

    _stripe_checks = _stripe_schedule.start()
    # Scheduled pay stub emails (#1950): looked at a minute after the start
    # and every fifteen minutes, so a run scheduled for today goes out
    # while the app is open, and one whose day passed while it was closed
    # goes out when it is opened again
    from app.services import stub_emails as _stub_emails

    _stub_email_task = _stub_emails.start()
    # Sign in with Google or Microsoft: a weekly refresh keeps the saved
    # sign-in from expiring while email goes unsent
    from app.services import email_oauth_keepalive as _email_keepalive

    _email_keepalive_task = _email_keepalive.start()
    # Connect to AI assistant (#1087): a kept link opens its line in a thread of its
    # own once the app is up; the relay being down never holds the start.
    from app.services import switchboard_link as _claude_line

    _claude_line.start_in_background()
    # A Server Edition host that may update itself overnight (#1991): off
    # unless an administrator turned it on; never a reason not to boot.
    try:
        from app.services import auto_update_server as _auto_update_server

        _auto_update_server.start()
        # the desktop app: how the last install ended, and the next download
        from app.services import auto_update_desktop as _auto_update_desktop

        _auto_update_desktop.start()
    except Exception as exc:
        _start_up_failure("automatic updates", exc)
    try:
        yield
    finally:
        _claude_line.stop()
        _claude_line.stop_retry(timeout=1.0)
        _claude_line.stop_owed_retry(timeout=1.0)
        await _scheduler.stop(_auto_enter)
        await _scheduler.stop(_stripe_checks)
        await _scheduler.stop(_stub_email_task)
        await _email_keepalive.stop(_email_keepalive_task)
        # #1538: the backup at close, when an administrator turned it on.
        # A server the desktop launcher started has usually been asked for
        # it already (POST /api/auth/company-closing), and then this makes
        # none; a server run without the launcher (Docker, uvicorn) makes it
        # here. It never raises and never holds the stop for a failure.
        try:
            import asyncio

            from app.services import close_backup as _close_backup

            await asyncio.to_thread(_close_backup.run_at_close)
        except Exception:
            logging.getLogger(__name__).exception("backup at close skipped")


# FastAPI 0.121+ serializes return values to JSON bytes directly via Pydantic
# (fast, and the reason ORJSONResponse was deprecated in 0.136). We let it use
# its default response class rather than pinning the now-deprecated ORJSON one.
app = FastAPI(
    title=PRODUCT_NAME,
    version=__version__,
    lifespan=lifespan,
    # every write that names a class names one of this company's (W-199)
    dependencies=[Depends(class_ids_checked)],
    description=(
        "Local bookkeeping API. Conventions an agent needs before writing:\n\n"
        "- **Unknown fields are rejected** (422 naming the field); nothing is "
        "silently dropped.\n"
        "- **Posted documents are voided, not deleted**: `POST /api/<resource>/"
        "{id}/void` (invoices, bills, payments, bill payments, credit memos, "
        "expenses, journal entries, in-kind gifts, job costs, estimates). `DELETE` on one "
        "answers 405 and names the void route. A pledge that will not be paid "
        "is written off (`POST /api/invoices/{id}/write-off`), not voided.\n"
        "- **A draft is not in the books.** `POST /api/invoices` posts the "
        'invoice unless it carries `"status": "draft"`; a draft owes nothing '
        "and takes no payment, credit or email until `POST /api/invoices/{id}/"
        "post`, and it alone can be deleted (`DELETE /api/invoices/{id}`). An "
        "invoice in the books and not marked sent is `open`.\n"
        "- **`tax_rate` on a document is a fraction** (0.089 = 8.9%), kept "
        "to six places (0.08875 = 8.875%); `default_tax_rate` in settings is "
        'a percent string ("8.9"). Divide by 100. A new invoice, sales '
        "receipt, estimate, credit memo or recurring invoice sent without "
        "`tax_rate` starts at `default_tax_rate`, as the app's forms do (a "
        "credit memo for an invoice at that invoice's rate); send 0 for no "
        "tax. An update without it keeps the rate.\n"
        "- **`terms` names an entry on `/api/payment-terms`** (its rule gives "
        "the due date and any early-payment discount; the document keeps the "
        "term it was saved under); text that is neither on the list nor "
        "`Net N` is due in 30 days and the document's `terms_note` says so. "
        "A payment's `allocations[].discount` must be one the document's "
        "terms offer, else an administrator sends `allow_discount_override`, "
        "which the payment records.\n"
        "- **An API token works in the company it was made in only.** On a "
        "server that keeps more than one company, every request names that "
        "company with `X-SlowBooks-Company: <file>.db` (the value Settings, "
        "API Tokens shows); without it, or with another company's file, the "
        "token is refused with a 401 that says so, the same answer a mistyped "
        "token gets.\n"
        "- Enumerated fields are enums in this spec; read the allowed values "
        "here rather than guessing."
    ),
)


# ---- Rate limiting (Phase 9.7) ----
# limiter is defined in app.services.rate_limit so routes can import it
# without circular-importing the app module. Toggle via RATE_LIMIT_ENABLED
# env var (tests use 0 to avoid per-process counter bleed).
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


def _company_terms():
    """The vocabulary the company sees, read fresh: one settings row. Never
    raises — an error response must not fail because of its wording."""
    from app.services.terminology import Terms, terms_from_db

    # Looked up on the module, not bound at import: the test harness and
    # the desktop launcher both repoint app.database.SessionLocal.
    import app.database as database

    try:
        db = database.SessionLocal()
        try:
            return terms_from_db(db)
        finally:
            db.close()
    except Exception:
        return Terms("business")


async def _method_not_allowed_handler(request: Request, exc: StarletteHTTPException):
    """Two things every HTTP error passes through.

    A bare 405 on DELETE /api/<doc>/<id> names nothing. Posted documents
    are never deleted — they are voided, which keeps the audit trail and
    reverses the ledger — and the void route exists one segment further
    down. Say so in the body (2.9.0 gate: an agent rebuilt a whole fixture
    to work around a 405 that could have pointed at POST .../void).

    And the words. Every page label goes through the terminology
    dictionary, and the sentences the server sends back never did — a
    nonprofit's Pledge screen said "Invoice not found" under it. Forty-two
    such sentences across the routes, three files wrapping any of them.
    Rather than forty-two edits, the swap happens here, once, at the
    boundary every HTTPException crosses: whole-word, case-preserving,
    and the protected words ("Sales Tax") stay by the dictionary's own
    rule. The vocabulary audit's walk of a running server is what found
    it (scripts/audit/vocab_walk.py)."""
    if (
        isinstance(exc.detail, str)
        and exc.detail
        and exc.status_code != 405
        # a sentence holding data (an email address, a mail server's
        # reply) is shown as it was written
        and not isinstance(exc.detail, AsWritten)
    ):
        terms = _company_terms()
        if terms.has_words:
            # data in a sentence is not prose: what a person typed (a
            # Sentence's data, said()) and any email address keep their
            # words, and only ours around them are reworded (in time that
            # grows only with the length of the sentence)
            worded = terms.worded(exc.detail)
            if worded != exc.detail:
                return JSONResponse(
                    status_code=exc.status_code,
                    headers=exc.headers,
                    content={"detail": worded},
                )
    if exc.status_code == 405 and request.method == "DELETE":
        candidate = request.url.path.rstrip("/") + "/void"
        # The spec is the flat, cached view of every mounted router.
        for template, ops in request.app.openapi().get("paths", {}).items():
            if "post" not in ops or not template.endswith("/void"):
                continue
            pattern = "^" + _re.sub(r"\{[^}]+\}", r"[^/]+", template) + "$"
            if _re.match(pattern, candidate):
                return JSONResponse(
                    status_code=405,
                    headers=exc.headers,
                    content={
                        "detail": (
                            "Posted documents are voided, not deleted: "
                            f"use POST {candidate}"
                        )
                    },
                )
    return await http_exception_handler(request, exc)


app.add_exception_handler(StarletteHTTPException, _method_not_allowed_handler)


# ---- Missing control account (issue #119) ----
# A posting path that cannot resolve the account it must debit or credit
# now raises instead of silently skipping its journal entry. Answer 409 —
# the request was valid, the company's chart is not — and name the account
# so the operator can restore it. Nothing was written: the raise happens
# before any journal line is built.
async def _missing_control_account_handler(request: Request, exc: Exception):
    logging.getLogger(__name__).warning(
        "posting refused: control account %s (%s) missing from the chart",
        getattr(exc, "number", "?"),
        getattr(exc, "name", "?"),
    )
    # "what customers owe — every invoice and payment" is written in the
    # business words; the company may not use them (see the handler above).
    return JSONResponse(
        status_code=409, content={"detail": _company_terms().worded(str(exc))}
    )


app.add_exception_handler(MissingControlAccount, _missing_control_account_handler)


# ---- Another company this server cannot open now (#358) ----
# A session chose a company the server serves, and its file is missing,
# locked, or from another version. 503 with the one sentence, never a
# traceback; the person can sign in to another company meanwhile.
async def _company_unavailable_handler(request: Request, exc: Exception):
    return JSONResponse(status_code=503, content={"detail": sentence_of(exc)})


app.add_exception_handler(CompanyUnavailable, _company_unavailable_handler)


# ---- No WeasyPrint on this install (#807) ----
# Every PDF route answered a plain-text 500 on an install without it. 503
# with the sentence naming what to install; Print pages need no WeasyPrint.
async def _pdf_engine_missing_handler(request: Request, exc: Exception):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


app.add_exception_handler(PdfEngineMissing, _pdf_engine_missing_handler)


# ---- A local template that fails (#1235) ----
# The sentence names the local file and says it is a local template; the
# built-in template is never used in its place, and no traceback is shown.
# The person sees the name in the folder and the line; the server path and
# the exception's own text go to the log only.
async def _local_template_handler(request: Request, exc: Exception):
    logging.getLogger(__name__).warning("%s", exc, exc_info=exc.__cause__)
    return JSONResponse(status_code=500, content={"detail": exc.user_text})


app.add_exception_handler(LocalTemplateError, _local_template_handler)


# ---- A value the database refuses (422, not 500) ----
# PostgreSQL enforces column widths and types that SQLite does not: a
# 301-character split memo, a number out of range. That is a problem with
# the data, not a server fault, and nothing was written (the request's
# session rolls back). Answer 422 with a fixed sentence; the driver's text
# carries the statement and its parameters, so it goes to the log only.
async def _data_error_handler(request: Request, exc: Exception):
    logging.getLogger(__name__).warning(
        "database refused a value: %s %s",
        request.method,
        request.url.path,
        exc_info=exc,
    )
    return JSONResponse(
        status_code=422,
        content={
            "detail": "A value in this request is too long or not valid for "
            "the database, so nothing was saved."
        },
    )


app.add_exception_handler(DataError, _data_error_handler)


# ---- Validation errors (422), in sentences ----
# FastAPI's own body with a plain "message" added to each entry ("Name is
# required.") for the page to show instead of validator text ("name: String
# should have at least 1 character" — explore 2.17.3, L5), and any text the
# entry echoes back in "input" cut to 200 characters (#810).
def _json_safe(value):
    """A 422 echoes what was sent, and JSON has no NaN or Infinity: a body
    carrying one (Python's JSON reader accepts them) turned the refusal
    into a 500. Name them as text instead."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


# How much of a refused value a 422 echoes back (#810): a 5,000-character
# name came back whole in the detail list. Each entry's "message" is the
# sentence; "input" is only a reminder of what was sent.
ECHO_LIMIT = 200


# Body keys whose value a 422 never repeats: a full Social Security number
# (#1654) sent beside a field that fails is answered as *** (a body-level
# error echoes the whole body).
_NEVER_ECHOED = frozenset({"ssn"})
# ...and a key that is a credential by its name: a password, a token, a
# secret, a bank feed's access address, a key of the kinds that are one
# (a region's field_key and a record's id are not), and every setting that
# is stored encrypted, whatever it is called.
_CREDENTIAL_WORDS = ("password", "passphrase", "secret", "token", "access_url")
_CREDENTIAL_KEYS = ("api_key", "apikey", "access_key", "private_key", "signing_key")


def _is_credential(key) -> bool:
    if not isinstance(key, str):
        return False
    name = key.lower()
    if name.endswith("_id") or name.endswith("_ids"):
        return False
    return (
        name in _ENCRYPTED_SETTINGS_KEYS
        or name.endswith(_CREDENTIAL_KEYS)
        or any(word in name for word in _CREDENTIAL_WORDS)
    )


def _never_echoed(key) -> bool:
    return key in _NEVER_ECHOED or _is_credential(key)


@functools.lru_cache(maxsize=None)
def _endpoint_takes_a_credential(endpoint) -> bool:
    try:
        hints = typing.get_type_hints(endpoint)
    except Exception:  # an annotation that cannot be resolved: no body model
        return False
    for hint in hints.values():
        fields = getattr(hint, "model_fields", None)
        if isinstance(fields, dict) and any(_is_credential(name) for name in fields):
            return True
    return False


def _takes_a_credential(request: Request) -> bool:
    """Whether the route's body has a field that is a credential. A refusal
    there repeats nothing it was sent: a misspelled field holds the
    credential all the same, and so does a body that is not an object."""
    # Settings takes any of them, under names that are not fields of a model
    if request.url.path.rstrip("/") == "/api/settings":
        return True
    endpoint = request.scope.get("endpoint")
    return callable(endpoint) and _endpoint_takes_a_credential(endpoint)


def _trim_echo(value):
    """The echoed input with every text in it cut to ECHO_LIMIT characters
    and an ellipsis (a body-level error echoes the whole body)."""
    if isinstance(value, str):
        return value if len(value) <= ECHO_LIMIT else value[:ECHO_LIMIT] + "…"
    if isinstance(value, dict):
        return {
            k: ("***" if _never_echoed(k) and v not in (None, "") else _trim_echo(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_trim_echo(v) for v in value]
    return value


def _echo_of(error: dict, nothing: bool = False):
    """What a 422 repeats of one error's input: trimmed, and *** for a
    field that is never repeated (an unknown ``ssn`` field elsewhere) and
    for everything sent to a route that takes a credential (``nothing``)."""
    loc = error.get("loc") or ()
    held = error["input"] not in (None, "")
    if held and (nothing or (loc and _never_echoed(loc[-1]))):
        return "***"
    return _trim_echo(error["input"])


async def _request_validation_handler(request: Request, exc: RequestValidationError):
    from app.services.validation_messages import with_messages

    terms = _company_terms()
    wording = terms.text if terms.has_words else None
    errors = _json_safe(jsonable_encoder(exc.errors()))
    nothing = _takes_a_credential(request)
    detail = [
        (
            {**e, "input": _echo_of(e, nothing)}
            if isinstance(e, dict) and "input" in e
            else e
        )
        for e in with_messages(errors, wording)
    ]
    return JSONResponse(status_code=422, content={"detail": detail})


app.add_exception_handler(RequestValidationError, _request_validation_handler)

# ---- Middleware registration ----
# All middleware is registered as one ordered block near the end of this
# module (the "Middleware stack" section), after require_session and
# ActingUserContextMiddleware are defined. Starlette makes the LAST-added
# middleware the OUTERMOST layer, and CORS plus the security-header
# middleware MUST sit OUTSIDE the auth gate (require_session): a CORS
# preflight is unauthenticated and has to be answered before auth, and the
# gate's own 401/403/503 responses have to carry the security headers.
# security_headers and require_session are only DEFINED below; the single
# registration block at the end wires the whole stack in the right order.


# Content-Security-Policy: defense in depth against XSS even if autoescape
# misses a sink. 'self' for scripts/styles + 'unsafe-inline' for the inline
# bootstrap script in index.html. Tighten to a nonce-based CSP once the SPA
# is migrated off inline scripts.
# 'unsafe-eval' is added ONLY under the desktop launcher. pywebview builds
# every window.pywebview.api method with `new Function(...)` (its js/api.js),
# and WebKit enforces the page's CSP on that call even though pywebview
# injects the script itself: under the strict policy WKWebView threw
# "Refused to evaluate a string as JavaScript because 'unsafe-eval' ... is
# not an allowed source" and the bridge stayed permanently empty — Save PDF,
# print preview, Save backup, Show in folder, the company picker: all dead
# on macOS, silently (2.9.0 gate, round 3; the policy dates from v2.1.0, so
# every macOS build since then). Chromium lets injected scripts bypass CSP,
# which is why Windows never showed it. Measured on macbase1 with a
# three-way probe: strict CSP → EvalError; + 'unsafe-eval' → api populated;
# no CSP → api populated. A browser install (Server Edition / Docker) has
# no bridge and keeps the strict policy.
def _build_csp(desktop: bool) -> str:
    script_src = "script-src 'self' 'unsafe-inline'"
    if desktop:
        script_src += " 'unsafe-eval'"
    script_src += " https://js.stripe.com; "
    return (
        "default-src 'self'; " + script_src + "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; "
        "font-src 'self' data:; "
        "connect-src 'self' https://api.stripe.com; "
        "frame-src blob: https://js.stripe.com https://hooks.stripe.com; "
        "frame-ancestors 'none'; "
        "form-action 'self'; "
        "base-uri 'self'; "
        "object-src 'none'"
    )


_CSP_STRICT = _build_csp(desktop=False)
_CSP_DESKTOP = _build_csp(desktop=True)
# The launcher sets this for every server it starts — the windowed app AND
# Server Edition's headless --serve-lan (system.py reads it for the update
# check), so the flag alone over-reaches: it served 'unsafe-eval' to LAN
# browsers (Keith, #98). The relaxation is for the native web view, which
# only ever connects from loopback, so require both.
_DESKTOP_FLAG = os.environ.get("SLOWBOOKS_DESKTOP") == "1"


def _is_loopback(host: str | None) -> bool:
    if not host:
        return False
    if host in ("localhost", "::1"):
        return True
    try:
        import ipaddress

        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _csp_for(request: Request) -> str:
    """The desktop policy only for the desktop shell: launcher flag set AND
    the request came over loopback. A LAN browser talking to --serve-lan
    gets the strict policy exactly like a Docker install."""
    client = request.client.host if request.client else None
    if _DESKTOP_FLAG and _is_loopback(client):
        return _CSP_DESKTOP
    return _CSP_STRICT


# Backwards-compatible name: the policy this process serves to its own shell.
_CSP = _CSP_DESKTOP if _DESKTOP_FLAG else _CSP_STRICT


# Sent on every response (security_headers) and served as robots.txt's
# reason below.
_NO_INDEX = "noindex, nofollow, noarchive"


def _set_if_unset(headers, name: str, value: str) -> None:
    """Only write a header the route handler did not already set. Lets
    sensitive routes (portal, public pay page) opt into stricter values
    like Referrer-Policy: no-referrer."""
    if name not in headers:
        headers[name] = value


async def security_headers(request: Request, call_next):
    response = await call_next(request)
    # The desktop shell fetches documents from page JS and saves them
    # through its native bridge. Both WebView2 and WKWebView intercept a
    # Content-Disposition: attachment response at the network layer as a
    # download — the fetch() promise never resolves ("Failed to fetch" /
    # "Load failed"). app/routes/csv.py already served inline for these
    # requests; every other CSV and PDF producer had to remember to, and
    # the nonprofit report CSVs did not (2.9.0 gate: Save CSV → "Could not
    # load the document: Load failed" on macOS). Done once here instead.
    if request.headers.get("X-Slowbooks-Desktop"):
        disposition = response.headers.get("Content-Disposition", "")
        if disposition.lower().startswith("attachment"):
            response.headers["Content-Disposition"] = "inline" + disposition[10:]
    # JSON is UTF-8 (RFC 8259), but a client that finds no charset on the
    # Content-Type may guess: Windows PowerShell 5.1's Invoke-RestMethod
    # reads ISO-8859-1, so the QBO importer's "Payment — Dana" printed as
    # "Payment â€” Dana" (#742). FastAPI's serialization fast path and
    # JSONResponse both send a bare application/json (and a custom
    # default_response_class would switch that fast path off), so the
    # charset is named here, once, for every route, error handler and
    # gate refusal.
    if response.headers.get("content-type") == "application/json":
        response.headers["content-type"] = "application/json; charset=utf-8"
    _set_if_unset(response.headers, "X-Content-Type-Options", "nosniff")
    _set_if_unset(response.headers, "X-Frame-Options", "DENY")
    _set_if_unset(
        response.headers, "Referrer-Policy", "strict-origin-when-cross-origin"
    )
    _set_if_unset(
        response.headers,
        "Permissions-Policy",
        "camera=(), microphone=(), geolocation=()",
    )
    # WebView2's persistent desktop profile heuristically caches responses
    # that carry validators (ETag/Last-Modified) but no Cache-Control — after
    # an app update it kept rendering the previous version's cached HTML/JS.
    # no-cache still allows ETag/304 revalidation (free on localhost) but
    # forbids serving from cache without asking.
    _set_if_unset(response.headers, "Cache-Control", "no-cache")
    _set_if_unset(response.headers, "Content-Security-Policy", _csp_for(request))
    # A server reachable from the internet must not be listed by a search
    # engine: the sign-in and unlock screens it would list show the company's
    # name. Set on every response, overriding any route, so the HTML shell,
    # static files, the API, error and redirect responses, the portal and the
    # pay page all carry it. /robots.txt deliberately allows crawling: a
    # search engine only sees this header on a page it fetches, so a blanket
    # Disallow would leave an address it already lists in its results.
    response.headers["X-Robots-Tag"] = _NO_INDEX
    # HSTS instructs browsers to refuse plain HTTP for HSTS_MAX_AGE seconds.
    # Only emit when HTTPS is actually enforced; sending it under plain HTTP
    # would lock users out if they later visit via http://.
    if FORCE_HTTPS:
        _set_if_unset(
            response.headers,
            "Strict-Transport-Security",
            f"max-age={HSTS_MAX_AGE}; includeSubDomains; preload",
        )
    return response


# ---- Auth gate (Phase 9.7) ----
# Single middleware that lets through static assets, the SPA shell, the
# auth routes themselves, /health, and the public customer pay page.
# Everything else demands an authenticated session.
#
# IMPORTANT: require_session must run INSIDE SessionMiddleware so that
# request.session is populated by the time the gate dispatches, and INSIDE
# CORS and the security-header middleware so a preflight is answered before
# auth and the gate's own refusals still carry the headers. The registration
# that enforces this lives in the "Middleware stack" section at the end of
# this module; see it for the full outer-to-inner order.
_AUTH_EXEMPT_PREFIXES = (
    "/static/",
    "/api/auth/",
    "/pay/",  # public Stripe customer-facing pay page
    "/portal/",  # employee self-service portal — token-based auth, no session
    # a print sheet made by POST /api/print-tokens under a sign-in (#823):
    # the one-time, minute-long token is the permission
    "/print/",
)
_AUTH_EXEMPT_EXACT = {
    "/",
    "/health",
    # The published AI docs (llms.txt, ai/agents-template.md) tell agents to
    # fetch the spec FIRST and "discover endpoints from the spec; do not
    # guess paths" — so gating it behind auth made the documented flow
    # impossible: the first call an agent is told to make returned 401.
    # The spec is a description of the interface, not business data; every
    # operation behind it still enforces auth and role scoping.
    "/openapi.json",
    "/analytics",  # redirect to SPA hash route
    "/favicon.ico",
    # The service worker (install as an app). A browser fetches it before any
    # sign-in and it has to answer at the site root to cover the whole site.
    # It is one static file that holds no data and caches nothing from /api.
    "/sw.js",
    "/robots.txt",  # for search engines: no sign-in, no company opened
    "/api/stripe/webhook",  # legacy alias — Stripe auth via signature
    "/api/mercury/webhook",  # Mercury raw-body HMAC authenticates deliveries
}
# Provider payment routes that are public by design:
#   - webhook: the provider's signature is the authentication
#   - create-checkout-session: called from the unauthenticated /pay/{token}
#     page; the payment_token is the capability (and the route is
#     rate-limited). check-status is NOT here — it stays session-gated.
_AUTH_EXEMPT_RE = _re.compile(
    r"^/api/payments/[a-z0-9_]+/(webhook|create-checkout-session)$"
)


# ---------------------------------------------------------------------------
# Server Edition RBAC — coarse route-group policy, enforced centrally.
#
#   admin       everything
#   bookkeeper  every read but payroll and HR; every write of the daily
#               books; no administrative write (users, tokens, settings,
#               backups, companies, migration imports, employees, the bank
#               connections: _ADMIN_WRITE_PREFIXES)
#               ... with "Can run payroll" ticked on the user (#2010), also
#               what a Bookkeeper token with that box reaches
#               (_is_token_payroll_route): pay runs, tax forms, benefits,
#               deductions, union payroll, and an employee's record and pay;
#               and, for the person only, the direct deposit file and the
#               weekly timesheets (_is_person_payroll_route)
#   accountant  every read but payroll, HR and the employee directory;
#               writes journal entries and the reclassify tool only (#340)
#   readonly    GET/HEAD/OPTIONS only; not the audit log
#   any other   nothing (#1935)
#
# tests/role_route_matrix.txt lists every operation against each of these.
#
# Legacy sessions (issued before the principal model) carry no role and
# are treated as admin — they belong to the operator by definition.
# ---------------------------------------------------------------------------
_ADMIN_WRITE_PREFIXES = (
    "/api/users",
    "/api/tokens",
    "/api/settings",
    "/api/mercury/connect",
    "/api/stripe-invoicing/check-connection",
    # which Mercury account feeds which bank account wires the books, as
    # SimpleFIN's mapping is admin-only since 2.26.0 (#384)
    "/api/mercury/map",
    "/api/mercury/disconnect",
    "/api/mercury/webhook-settings",
    "/api/ledgersync/connect",
    "/api/ledgersync/map",
    "/api/ledgersync/disconnect",
    # a sign-in link to LedgerSync's page (add a bank, fix a connection):
    # whoever holds it can open it, so only an administrator asks for one
    "/api/ledgersync/bank-link",
    "/api/ledgersync/connections",
    # which bank account a bank's statements and check images belong to
    "/api/ledgersync/documents/link",
    "/api/backups",
    # Turning company-file encryption on or off is an administrator's
    # decision (#290); the route asks for the company's name as well.
    "/api/company-file",
    # Sending the books to an accountant, opening a copy and applying the
    # changes back are an administrator's (#346); the copy's own Send
    # changes back is a read
    "/api/accountants-copy",
    "/api/companies",
    "/api/migration",
    # Staff records carry SSN, pay rate and W-4 elections: creating or
    # editing one is HR, not daily books (GHSA-rh75-6834-f66j).
    "/api/employees",
    # The saved invoice messages are company settings by another name
    # (#392): kept under Settings, written by an administrator.
    "/api/invoice-messages",
    # The email templates are company settings too, kept under Settings:
    # changing one, previewing what was typed and sending a test are an
    # administrator's (2.34.1). Every role still reads them.
    "/api/email-templates",
    # The terms list is company setup too (#664): kept under Settings.
    "/api/payment-terms",
    # Cost categories (#1206): kept under Settings, and they decide which
    # accounts an invoice posts to.
    "/api/cost-categories",
    # Connect to AI assistant (#1087): linking to the relay makes a token, so it is
    # an administrator's like the tokens themselves; the status is a read.
    "/api/switchboard",
    # Update now (#765): downloading and opening an installer is an
    # administrator's (the route also refuses any API token).
    "/api/system/app-update",
    # Serve this office from this computer (#1961): asking Windows to make
    # this computer the office's server is an administrator's (the routes
    # also refuse any API token).
    "/api/server-edition",
    # Install updates automatically (#1991): the choice is an
    # administrator's (the route also refuses any API token). Every role
    # reads whether it is offered.
    "/api/system/auto-update",
)
# HR and payroll are admin functions, reads included: pay stubs, W-2s and
# 941s, NACHA files, benefit elections, garnishments and onboarding
# paperwork are the payroll clerk's, not the read-only reviewer's
# (docs/server-edition.md; GHSA-pwj7-6qq3-h4fj). Every method.
_ADMIN_ONLY_PREFIXES = (
    "/api/time-entries/weekly",
    "/api/time-entries/hours-report",
    "/api/payroll",
    "/api/tax-forms",
    "/api/document-audits",  # the forms' history and hash checks (#263)
    "/api/benefits",
    "/api/deductions",
    "/api/onboarding",
    # union locals, rate sheets and fund rates (#1654): payroll's
    "/api/union",
    # what each agent earns, owes and is paid (#1696)
    "/api/brokerage",
    "/api/reports/brokerage",
)
# The parts of an employee record that are a credential or a bank account:
# the self-service portal token (a full login as that employee —
# GHSA-rh68-48w8-pj8r), direct-deposit accounts, I-9 and other documents,
# E-Verify, year-to-date pay and its opening balance (#433), and the full
# Social Security number (#1654; no token reaches it, grant or not). The record
# itself stays listable by every role (time entries and job costing need
# the names) but is redacted for non-admins in the employees router.
_ADMIN_ONLY_EMPLOYEE_RE = _re.compile(
    r"^/api/employees/[^/]+/(portal-token|portal-access|everify|bank-accounts|documents|ytd|opening-ytd|ssn)(/|$)"
)
_READ_METHODS = ("GET", "HEAD", "OPTIONS")
_PRINT_TOKENS_PATH = "/api/print-tokens"
# An outside accountant's sign-in (#340) writes journal entries only: it
# posts them, voids its own (the journal router checks whose), and attaches
# the support behind one. Everything else it reads, the audit log included:
# seeing what moved is the job.
# ... and moves lines between accounts with the reclassify tool (#337),
# the accountant's own job: nothing new is posted, and the audit log
# names every line.
# ... and posts or voids the WIP schedule's adjusting entry, a journal entry
# the report computes.
_ACCOUNTANT_WRITE_RE = _re.compile(
    r"^/api/(journal(/\d+/void)?|attachments/journal_entry/\d+|reclassify"
    r"|reports/wip-schedule/(post|void))$"
)
# Reads that are a step in sending a document, so a bookkeeper's or an
# administrator's (#822): an invoice's public pay link opens the invoice to
# anyone holding it, and copying it is how the invoice goes out. A
# read-only or accountant sign-in or token never writes or sends, so it is
# refused the read too; the customer's page at /pay/<token> stays public.
_SENDING_READ_RE = _re.compile(r"^/api/payments/payment-link/[^/]+$")
# a path of that shape, to ask the role rules about the link itself
_PAY_LINK_PROBE = "/api/payments/payment-link/0"
PAY_LINK_REFUSAL = "Copying a payment link is a bookkeeper's; ask one to send it."
ACCOUNTANT_REFUSAL = (
    "An accountant's sign-in posts journal entries and reads everything "
    "else; it cannot make this change. An administrator can change the "
    "role under Settings → Users."
)


def _is_hr_sensitive(path: str) -> bool:
    return path.startswith(_ADMIN_ONLY_PREFIXES) or bool(
        _ADMIN_ONLY_EMPLOYEE_RE.match(path)
    )


def _role_allows(role: str, method: str, path: str) -> bool:
    # A role this version does not define is allowed nothing (#1935): it
    # used to fall through to the bookkeeper's rules at the end.
    if not is_known_role(role):
        return False
    if role == "admin":
        return True
    # Making a print page's one-time address (#823) is a read whatever the
    # method: the sheet is drawn under the caller's own role, so a read-only
    # or accountant sign-in prints what it can read and nothing more.
    if method == "POST" and path == _PRINT_TOKENS_PATH:
        return True
    if _is_hr_sensitive(path):
        return False
    is_read = method in _READ_METHODS
    if role == "readonly":
        # Field finding: audit payloads snapshot full record contents
        # (tax ids, addresses) — "read the books" shouldn't mean "read
        # every historical value of every field".
        return (
            is_read
            and not path.startswith("/api/audit")
            and not _SENDING_READ_RE.match(path)
        )
    if role == "accountant":
        # an outside role: the employee directory (pay rates, filing status,
        # the last four of a Social Security number) is HR's, not the
        # books' (2.24.0 gate, macbase1's question on round 1)
        if path.startswith("/api/employees"):
            return False
        if is_read and _SENDING_READ_RE.match(path):
            return False
        return is_read or (method == "POST" and bool(_ACCOUNTANT_WRITE_RE.match(path)))
    # bookkeeper: full read, all daily-books writes, no admin writes
    if is_read:
        return True
    return not path.startswith(_ADMIN_WRITE_PREFIXES)


# What a token's "Can make backups" permission reaches (#434): make one,
# list them, download one. Restore is not here, and is refused to every
# token before the role is asked.
_TOKEN_BACKUP_DOWNLOAD_RE = _re.compile(r"^/api/backups/download/[^/]+$")
COMBINED_REPORTS_PREFIX = "/api/reports/combined-"
from app.services.combined_reports import (  # noqa: E402
    NO_TOKENS as COMBINED_REPORTS_TOKEN_REFUSAL,
)

BANK_DOCUMENTS_PREFIX = "/api/ledgersync/documents"
BANK_DOCUMENTS_TOKEN_REFUSAL = (
    "An API token cannot read bank statements or check images: they show "
    "full account numbers and signatures, so they stay with a person signed "
    "in to SlowBooks Pro."
)
TOKEN_RESTORE_REFUSAL = (
    "An API token cannot restore a backup: restoring replaces the whole "
    "company, so it stays with an administrator signed in to SlowBooks Pro."
)


# What a token's "Can run payroll" permission reaches (#755): pay runs, tax
# forms and their audit history, benefits and deductions, every method; an
# employee listed, read, added or edited, and its year-to-date pay. Never a
# DELETE under /api/employees, and never the parts that are a credential or
# an identity paper: the portal login and access, bank accounts, documents,
# E-Verify, onboarding, and the NACHA direct-deposit file.
_TOKEN_PAYROLL_PREFIXES = (
    "/api/payroll",
    "/api/tax-forms",
    "/api/document-audits",
    "/api/benefits",
    "/api/deductions",
    "/api/union",
)
_TOKEN_PAYROLL_EMPLOYEE_RE = _re.compile(
    r"^/api/employees(/\d+(/(ytd|opening-ytd))?)?/?$"
)
# The NACHA file decrypts every employee's full routing and account number
# and takes the company's originating account from the request: a bank
# credential, so it stays with a signed-in administrator, grant or not.
# Emailing pay stubs (#1950) sends payroll papers out of the company and
# locks them with each employee's password: the same, for every method.
_TOKEN_PAYROLL_NEVER_RE = _re.compile(
    r"^/api/payroll/(?:[^/]+/nacha|(?:[^/]+/)?stub-emails)(/|$)"
)


# What a token's "Can read tax forms" permission reaches (#1755): the tax
# forms, and the local tax report with its CSV, the same kind of figures for a
# local collector. GET only, so a later POST beside them is not granted by
# accident. Not pay runs, pay stubs, employee records, the forms' audit
# history or the rest of local tax; and full Social Security numbers stay
# refused to every token by the routes themselves (#1654).
_TOKEN_LOCAL_TAX_REPORT_RE = _re.compile(r"^/api/payroll/local-tax/report(/csv)?$")


def _under(path: str, prefix: str) -> bool:
    """`path` is `prefix` or below it, segment by segment: a later route
    named /api/payroll-export would not ride on /api/payroll's grant."""
    return path == prefix or path.startswith(prefix + "/")


def _is_token_payroll_route(method: str, path: str) -> bool:
    if _TOKEN_PAYROLL_NEVER_RE.match(path):
        return False
    if any(_under(path, p) for p in _TOKEN_PAYROLL_PREFIXES):
        return True
    return method != "DELETE" and bool(_TOKEN_PAYROLL_EMPLOYEE_RE.match(path))


# What a Bookkeeper's SIGN-IN with the box reaches beyond a token's: the rest
# of running payroll that a person at the screen does. The direct deposit
# file for a processed run, from the originating account saved in Settings
# (a read: the POST that takes another originating account in its body stays
# an administrator's), and the employees' weekly timesheets with their
# review and the hours report that feeds a pay run. Never a token's.
_PERSON_PAYROLL_PREFIXES = (
    "/api/time-entries/weekly",
    "/api/time-entries/hours-report",
)
# Only the file itself: emailing pay stubs (#1950) stays an administrator's.
_PERSON_NACHA_RE = _re.compile(r"^/api/payroll/[^/]+/nacha/?$")


def _is_person_payroll_route(method: str, path: str) -> bool:
    if _is_token_payroll_route(method, path):
        return True
    if method in ("GET", "HEAD") and _PERSON_NACHA_RE.match(path):
        return True
    return any(_under(path, p) for p in _PERSON_PAYROLL_PREFIXES)


def _is_token_tax_form_route(method: str, path: str) -> bool:
    return method == "GET" and (
        _under(path, "/api/tax-forms") or bool(_TOKEN_LOCAL_TAX_REPORT_RE.match(path))
    )


def _is_token_backup_route(method: str, path: str) -> bool:
    if path == "/api/backups":
        return method in ("GET", "HEAD", "POST")
    return method in ("GET", "HEAD") and bool(_TOKEN_BACKUP_DOWNLOAD_RE.match(path))


ACCOUNTANT_READ_REFUSAL = (
    "An accountant's sign-in reads the books, but payroll, HR and employee "
    "records stay with an administrator."
)


def _role_refusal(role: str, method: str = "POST", path: str = "") -> str:
    """The sentence a refused request gets: the accountant's says what the
    role is for (#340), and for a read, what it cannot see (#659: the
    employee routes are an administrator's even to read); the others keep
    the one the pages pin. A read that is a step in sending (the pay link,
    #822) says whose it is, to either role."""
    if not is_known_role(role):
        return UNKNOWN_ROLE_REFUSAL
    if method in _READ_METHODS and _SENDING_READ_RE.match(path):
        return PAY_LINK_REFUSAL
    if role == "accountant":
        return (
            ACCOUNTANT_READ_REFUSAL if method in _READ_METHODS else ACCOUNTANT_REFUSAL
        )
    return "Your role doesn't allow this action"


async def require_session(request: Request, call_next):
    try:
        response = await _require_session(request, call_next)
    except CompanyUnavailable as exc:
        # The session's company cannot be opened now (#358): the gate itself
        # opens it (the company id, the copy's mode) before any route runs,
        # so the sentence is answered here too, as a 503, never a traceback.
        response = JSONResponse(status_code=503, content={"detail": sentence_of(exc)})
    served = getattr(request.state, "company_served", None)
    if served is not None:
        response.headers[_COMPANY_SERVED_HEADER] = served
    return response


def _from_this_apps_own_address(request: Request) -> bool:
    """The request comes from this computer's loopback address, or from the
    one address this app listens on, which is the address the AI assistant
    connection calls the app at (switchboard_link._app_base_url)."""
    host = getattr(request.client, "host", None) or ""
    if host in _LOOPBACK_HOSTS:
        return True
    from urllib.parse import urlsplit

    from app.services.switchboard_link import _app_base_url

    own = urlsplit(_app_base_url()).hostname or ""
    return bool(host) and host == own


def api_token_refusal(request: Request):
    """(the token's principal, None) when the gate lets the request's API
    token in, else (the principal or None, the response the gate refuses it
    with). The gate and the sign-in status (/api/auth/status) both ask
    this, so a token is refused by one rule wherever it is sent."""
    token_principal = None
    auth_header = request.headers.get("authorization") or ""
    if auth_header.startswith("Bearer "):
        token_principal = _resolve_api_token(auth_header[7:].strip())
        if request.scope.get(_COMPANY_NOT_NAMED):
            # On a firm's install (#1961) the token named a company this
            # server does not serve: it is answered as a secret that matches
            # nothing, after the same lookup, so the answer does not say
            # which company files exist. Whatever the lookup found in the
            # company the server was started for is not the token's.
            token_principal = None
    if token_principal is not None and token_principal.get("revoked"):
        # A revoked token says so (#434): the client that holds it is
        # usually unattended, and "Not authenticated" sent its operator
        # to the sign-in page. A secret that matches nothing stays vague.
        return token_principal, JSONResponse(
            status_code=401,
            content={"detail": REVOKED_REFUSAL.format(label=token_principal["label"])},
            headers={_TOKEN_REFUSED_HEADER: "1"},
        )
    if token_principal is not None and token_principal.get("maker_gone"):
        return token_principal, JSONResponse(
            status_code=401,
            content={
                "detail": MAKER_GONE_REFUSAL.format(label=token_principal["label"])
            },
            headers={_TOKEN_REFUSED_HEADER: "1"},
        )
    if token_principal is None:
        # On a server with several companies a Bearer token that matches
        # nothing in the company the request was answered from is told that
        # tokens are per company (#1296). Only this company was searched,
        # so a wrong secret and another company's token get one answer.
        bearer = auth_header.startswith("Bearer ")
        from app.services import served_companies as _sc

        detail = (
            TOKEN_COMPANY_REFUSAL if bearer and _sc.enabled() else "Not authenticated"
        )
        return token_principal, JSONResponse(
            status_code=401,
            content={"detail": detail},
            headers={_TOKEN_REFUSED_HEADER: "1"} if bearer else None,
        )
    if (
        token_principal.get("link") or _is_link_label(token_principal.get("label"))
    ) and not (
        _from_the_link(request.headers) and _from_this_apps_own_address(request)
    ):
        # Honored only from the connection itself: its own header (see
        # api_token_service.LINK_ORIGIN_HEADER), and from this app's own
        # address as well. The address alone is not proof: a tunnel or a
        # plain forward on this computer that adds no X-Forwarded-For makes
        # an outside request look like loopback.
        return token_principal, JSONResponse(
            status_code=401,
            content={"detail": LINK_TOKEN_ADDRESS_REFUSAL},
        )
    # From here every answer to the token names the company it came
    # from (require_session adds the header).
    from app.services import served_companies as _sc

    request.state.company_served = _sc.current_file() or ""
    if token_principal.get("role") == "admin":
        # Tokens have not been made as administrators since 2.29.0
        # (#434), but one made earlier kept working until revoked
        # (#659). It is refused now, with what to do instead; the
        # row stays, flagged under Settings, API Tokens, until an
        # administrator revokes it.
        return token_principal, JSONResponse(
            status_code=403,
            content={
                "detail": ADMIN_TOKEN_REFUSAL.format(label=token_principal["label"])
            },
        )
    if _api_packs.pack_missing(token_principal.get("pack")):
        # Limited to a pack this version does not define (#1792): what the
        # limit was is unknown, so nothing is let through.
        return token_principal, JSONResponse(
            status_code=403,
            content={
                "detail": _api_packs.PACK_MISSING_REFUSAL.format(
                    label=token_principal["label"], key=token_principal["pack"]
                )
            },
        )
    return token_principal, None


async def _require_session(request: Request, call_next):
    path = request.url.path
    if (
        path in _AUTH_EXEMPT_EXACT
        or path.startswith(_AUTH_EXEMPT_PREFIXES)
        or _AUTH_EXEMPT_RE.match(path)
    ):
        # The quiet meter (#1991): the portal, the pay page and a print
        # sheet are someone using this server, with no sign-in to say so.
        _quiet_meter.touch_public(path)
        return await call_next(request)
    token_principal = None
    token_grant = False
    # Can run payroll on a Bookkeeper's sign-in (#2010): off until the user's
    # row, re-read below, says otherwise.
    session_payroll = False
    # Hide donor identity (#1969): off until the token or the Read-only
    # user's row says otherwise below.
    hide_donors = False
    _donor_privacy.begin(False)
    if request.session.get("authenticated") is True:
        if _signed_in_before_this_start(request.session):
            # Settings -> "Ask for the password each time SlowBooks Pro
            # starts": this session dates from before the app last started.
            request.session.clear()
            return JSONResponse(
                status_code=401,
                content={"detail": _RESTARTED_MESSAGE},
            )
        if _signed_in_to_another_company(request.session):
            # A sign-in belongs to the company it was made in (R6-1).
            request.session.clear()
            return JSONResponse(
                status_code=401,
                content={"detail": _ANOTHER_COMPANY_MESSAGE},
            )
        # Revocable sessions: the signed cookie is no longer trusted
        # on its own. Re-read the user this session names (one cheap lookup
        # on this company's DB) and sign the session out when it has been
        # deactivated, its role or password changed since, or the row is
        # gone. The role comes from the row too, so a demotion takes effect
        # on the next request instead of living in the cookie.
        # Off the event loop (#959): the lookup opens a session and waits
        # for a pooled connection; run on the loop's thread, an empty pool
        # froze every request for the checkout timeout, and the handlers
        # holding the connections could not hand them back meanwhile.
        state, db_role, db_version = await run_in_threadpool(
            _check_session_user, request.session
        )
        if state == "revoked":
            # the sign-in screen stays in this person's company (W-255)
            _end_sign_in_keeping_company(request.session)
            return JSONResponse(
                status_code=401,
                content={"detail": _SESSION_ENDED_MESSAGE},
            )
        if state == "restored":
            # A backup was restored since this sign-in: its user row is
            # gone with the books it was made in. The sign-in screen stays
            # in this company and says why, once (W-255).
            _end_sign_in_keeping_company(request.session, _RESTORED_MESSAGE)
            return JSONResponse(
                status_code=401,
                content={"detail": _RESTORED_MESSAGE},
            )
        if state == "restoring":
            # This company's books are being replaced: wait, signed in.
            return JSONResponse(
                status_code=503,
                content={"detail": _RESTORING_MESSAGE},
            )
        if state == "ok":
            role = db_role
            # Keep the cookie's own copy honest: routes that gate on
            # request.session["role"] (user management, company switch) then
            # see the demotion too, not the stale role the cookie carried.
            if request.session.get("role") != db_role:
                request.session["role"] = db_role
            request.session[_SESSION_VERSION_KEY] = db_version
            # The box, from the row the lookup above has just read: ticked,
            # cleared, the role changed or the user turned off, it is this
            # request's answer. A session that names no row never has it.
            session_payroll = (
                role == "bookkeeper"
                and request.session.get(_SESSION_PAYROLL_KEY) is True
            )
            if role == "readonly":
                hide_donors = await run_in_threadpool(
                    _donor_privacy.user_hides, request.session
                )
        else:  # "skip": a legacy / desktop session that names no user row
            role = request.session.get("role") or "admin"
    else:
        # Scoped API tokens: non-human principals (agents, integrations)
        # authenticate with `Authorization: Bearer sbp_...` and wear a role
        # exactly like a user. Session auth always wins when present.
        token_principal, refused = api_token_refusal(request)
        if refused is not None:
            return refused
        # A token limited to an API pack (#1792) calls the pack's operations
        # and no others. This only takes away: what is in the pack still
        # answers to the token's role and permissions below. The path is the
        # one the router matches.
        limit = token_principal.get("pack")
        if limit is not None:
            its_pack = _api_packs.pack(limit)
            if not _api_packs.allows(its_pack, request.method, request.scope["path"]):
                return JSONResponse(
                    status_code=403,
                    content={
                        "detail": _api_packs.PACK_REFUSAL.format(
                            label=token_principal["label"],
                            title=its_pack.title,
                            key=its_pack.key,
                        )
                    },
                )
        # Tokens cannot manage identities — a leaked bookkeeper token must
        # not be able to mint itself an admin token or a user account.
        if path.startswith(("/api/users", "/api/tokens")):
            return JSONResponse(
                status_code=403,
                content={"detail": "API tokens cannot manage users or tokens"},
            )
        # The AI assistant connection (#1087) is a signed-in person's: the
        # assistant holding its token must not mint itself sign-in codes
        # or end its own connection, nor read its state.
        if path.startswith("/api/switchboard"):
            return JSONResponse(
                status_code=403,
                content={
                    "detail": "An API token cannot reach the AI assistant connection."
                },
            )
        # Serving the office from this computer (#1961) changes the computer,
        # not the books: a signed-in administrator's, at the window, never a
        # token's and so never the AI assistant's, whatever its role.
        if path.startswith("/api/server-edition"):
            return JSONResponse(
                status_code=403,
                content={
                    "detail": "An API token cannot serve the office or stop serving it."
                },
            )
        # A bank's statements and its check images show whole account and
        # routing numbers and signatures: a signed-in person's to open, never
        # a token's and so never the AI assistant's, whatever its role. The
        # lists go with the files (payees, check numbers).
        if _under(path, BANK_DOCUMENTS_PREFIX):
            return JSONResponse(
                status_code=403,
                content={"detail": BANK_DOCUMENTS_TOKEN_REFUSAL},
            )
        # A combined report (#1983) reads several company files: a signed-in
        # person's, who is checked against each one. A token works in the
        # one company it was made in, so it (and the AI assistant) gets none.
        if path.startswith(COMBINED_REPORTS_PREFIX):
            return JSONResponse(
                status_code=403,
                content={"detail": COMBINED_REPORTS_TOKEN_REFUSAL},
            )
        # Restoring a backup replaces the whole company: a signed-in
        # administrator's, never a token's, whatever its role (#434).
        if path.startswith("/api/backups/restore"):
            return JSONResponse(
                status_code=403,
                content={"detail": TOKEN_RESTORE_REFUSAL},
            )
        role = token_principal["role"]
        hide_donors = bool(token_principal.get("hide_donor_identity"))
        # ... and a token that hides donor identity makes no backups, even
        # if its row says both (#1969): a backup is the whole company file.
        allow_backups = bool(token_principal.get("allow_backups")) and not hide_donors
        # "Can run payroll" and "Can import" (#755) ride on a bookkeeper's
        # role only; Settings refuses them on any other, and a row that
        # carries one anyway gets nothing from it.
        allow_payroll = role == "bookkeeper" and bool(
            token_principal.get("allow_payroll")
        )
        allow_imports = role == "bookkeeper" and bool(
            token_principal.get("allow_imports")
        )
        # "Can read tax forms" (#1755) is a read, so it rides on any role.
        allow_tax_forms = bool(token_principal.get("allow_tax_forms"))
        # get_db reads this to stamp audit attribution ("token:<label>")
        request.state.token_principal = {
            "username": "token:" + token_principal["label"],
            "label": token_principal["label"],
            "ends_with_maker": bool(token_principal.get("ends_with_maker")),
            "role": role,
            "allow_backups": allow_backups,
            "allow_payroll": allow_payroll,
            "allow_imports": allow_imports,
            "allow_tax_forms": allow_tax_forms,
            "hide_donor_identity": hide_donors,
            "pack": limit,
        }
        # Permissions an administrator set on the token, on top of its role:
        # "Can make backups" (#434) makes, lists and downloads this
        # company's backups; "Can run payroll" and "Can import" (#755); "Can
        # read tax forms" (#1755).
        token_grant = (
            (allow_backups and _is_token_backup_route(request.method, path))
            or (allow_payroll and _is_token_payroll_route(request.method, path))
            or (allow_imports and _under(path, "/api/migration"))
            or (allow_tax_forms and _is_token_tax_form_route(request.method, path))
        )

    # A role this version does not define (#1935: a file edited by hand, or
    # one a newer version wrote) is refused here, before a token's
    # permissions or a person's own preferences are asked: those ride on a
    # role, and this one is not known. Sign-in status and Sign out are under
    # /api/auth/, which never reaches this gate, so the page can say why.
    if not is_known_role(role):
        return JSONResponse(
            status_code=403,
            content={
                "detail": (
                    UNKNOWN_ROLE_REFUSAL
                    if token_principal is None
                    else UNKNOWN_ROLE_TOKEN_REFUSAL
                )
            },
            headers={UNKNOWN_ROLE_HEADER: "1"},
        )

    # A Bookkeeper's sign-in with "Can run payroll" (#2010) reaches what a
    # Bookkeeper token with the same box reaches, by the same rule, plus the
    # direct deposit file and the weekly timesheets a person running payroll
    # works with (_is_person_payroll_route). The credential and bank-account
    # parts of an employee, onboarding and a delete stay a signed-in
    # administrator's.
    # may_run_payroll (app.routes._roles) reads the stamp, so pay is shown
    # to this sign-in wherever it is hidden from one that cannot run payroll.
    request.state.session_payroll = session_payroll
    person_grant = session_payroll and _is_person_payroll_route(request.method, path)
    # A signed-in person's own preferences (#480: Enter moves between
    # fields, the decimal point; the dashboard's order) are theirs to set
    # whatever the role: they change nothing in the books, and the row is
    # the person's own (app.routes.preferences). Not a token's: a token has
    # no screen and no row of its own.
    own_preference = token_principal is None and path.startswith("/api/preferences/")
    # Hide donor identity (#1969): donor and customer records and the
    # donor-level reports are refused whatever the role or a grant allows;
    # every other answer is numbered on its way out, below.
    if hide_donors and _donor_privacy.refused(request.scope["path"]):
        return _donor_privacy.refusal_response()
    # ...and a token may not write one: its row would be user_id NULL,
    # which on a password-only book is the operator's own preferences.
    if (
        token_principal is not None
        and path.startswith("/api/preferences/")
        and request.method not in _READ_METHODS
    ):
        return JSONResponse(
            status_code=403,
            content={"detail": "An API token has no preferences of its own to set."},
        )
    # an invoice answer carries its payment link's token only for a reader
    # the link itself is open to (#822)
    # ... nor for a reader donor identity is hidden from (#1969): the page
    # behind the link is addressed to the donor by name
    _pay_link_hidden.set(hide_donors or not _role_allows(role, "GET", _PAY_LINK_PROBE))
    if (
        not token_grant
        and not person_grant
        and not own_preference
        and not _role_allows(role, request.method, path)
    ):
        return JSONResponse(
            status_code=403,
            content={"detail": _role_refusal(role, request.method, path)},
        )
    # An accountant's copy (#346) takes journal entries and nothing else,
    # whoever is signed in: the one permission the copy has.
    if not path.startswith("/api/auth/"):
        from app.services import accountants_copy as _ac

        copy = _ac.mode()
        if copy and not _ac.copy_gate(request.method, path):
            return JSONResponse(
                status_code=403,
                content={
                    "detail": _ac.COPY_MODE_MESSAGE.format(day=copy["dividing_date"])
                },
            )
    if (
        token_principal is None
        and request.session.get("must_change_password")
        # the shell's own reads, which the page that sets the password is
        # drawn from: the version and the company's words (2.24.0 gate,
        # W-18 / NEW-149: refused, the shell stopped before the form)
        and not (
            request.method in _READ_METHODS and path in ("/api/system", "/api/settings")
        )
    ):
        # an invited sign-in with its one-time password (#345): the only
        # thing it can do is set a password of its own (the auth routes
        # are exempt above)
        return JSONResponse(
            status_code=403,
            content={
                "detail": "Set a password of your own first: the one you signed "
                "in with was for one use."
            },
        )

    # Idle session cap. Sliding window — every authenticated hit refreshes
    # `last_activity`, so a session that's actively in use never trips this.
    # Disabled when SESSION_IDLE_TIMEOUT_SECONDS = 0 (test harness, dev).
    if SESSION_IDLE_TIMEOUT_SECONDS > 0 and token_principal is None:
        now = int(_time.time())
        last = request.session.get("last_activity")
        if isinstance(last, int) and (now - last) > SESSION_IDLE_TIMEOUT_SECONDS:
            request.session.clear()
            return JSONResponse(
                status_code=401,
                content={"detail": _IDLE_EXPIRED_MESSAGE},
            )
        request.session["last_activity"] = now

    # The quiet meter (#1991): this request passed the gate, as a person or
    # as a token. A server that updates itself overnight waits until there
    # has been none for a while.
    _quiet_meter.touch(request.method, path, token_principal is not None)

    # A person is signed in to this server's own company: the app's own run
    # of the schedules, which waits for one when the company has a password,
    # may go (2.31.1 gate W-70). A sign-in the app remembers counts as much
    # as one typed; an API token, and a one-time password not yet replaced,
    # do not.
    if (
        token_principal is None
        and not request.session.get("must_change_password")
        and _served_company.get() is None
    ):
        from app.services import scheduler as _scheduler

        _scheduler.note_sign_in(
            request.session.get("username") or "operator",
            request.session.get("role"),
        )

    if hide_donors:
        # The reader is not shown who gave (#1969): no search by a name on
        # the way in, and every name numbered on the way out. Off the event
        # loop for the names themselves, which are read from the books.
        _donor_privacy.begin(True)
        await run_in_threadpool(_donor_privacy.prepare, request.scope)
        await _donor_privacy.body_without_unseen(request)
        response = await call_next(request)
        return await _donor_privacy.numbered(response, request.scope["path"])
    return await call_next(request)


class ActingUserContextMiddleware:
    """Pure-ASGI middleware: stamp the acting username into a contextvar
    for the audit hooks (which live at the SQLAlchemy layer and can't see
    the request).

    Deliberately NOT a BaseHTTPMiddleware — those run the downstream app
    in a separate task, and contextvar propagation across that hop proved
    unreliable on the frozen Windows build (field report: every audit row
    showed no user despite the middleware setting the var). Pure ASGI
    runs in the same task; the value is visible to everything downstream
    unconditionally.

    Must be registered BEFORE SessionMiddleware's add_middleware call so
    SessionMiddleware wraps outside us and scope["session"] is populated.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        # The quiet meter (#1991): every request that is someone's work is
        # counted while it is in flight. One addition here, one subtraction
        # when it is answered.
        if not _quiet_meter.counts(scope.get("path") or ""):
            return await self._serve(scope, receive, send)
        _quiet_meter.enter()
        try:
            return await self._serve(scope, receive, send)
        finally:
            _quiet_meter.leave()

    async def _serve(self, scope, receive, send):
        session = scope.get("session") or {}
        acting = None
        override = None
        if session.get("authenticated") is True:
            acting = session.get("username") or "operator"
            # The closing-date override password a signed-in person resent a
            # refused change with (get_db also stamps it on the Session).
            wanted = _CLOSING_PASSWORD_HEADER.lower().encode("latin-1")
            for name, value in scope.get("headers") or []:
                if name == wanted:
                    override = _closing_password_from_header(value.decode("latin-1"))
        token = _acting_username.set(acting)
        # an import's writes say which import made them (#894)
        source_token = _acting_source.set(
            _import_source(scope.get("method") or "", scope.get("path") or "")
        )
        override_token = _closing_date_password.set(override)
        # The company this request works in (#358), here for the same reason
        # as the username: every Session the request opens binds to it.
        company = _request_company(scope, session)
        if session.get("authenticated") is not True and (
            company is not None or _names_a_company(scope)
        ):
            company = _company_on_a_firms_install(scope, company)
        if company is _UNSERVED:
            _acting_username.reset(token)
            _acting_source.reset(source_token)
            _closing_date_password.reset(override_token)
            response = JSONResponse(
                status_code=421, content={"detail": UNSERVED_COMPANY_REFUSAL}
            )
            return await response(scope, receive, send)
        company_token = _served_company.set(company)
        try:
            await self.app(scope, receive, send)
        finally:
            _served_company.reset(company_token)
            _closing_date_password.reset(override_token)
            _acting_source.reset(source_token)
            _acting_username.reset(token)


# what _request_company answers for a company header the server cannot honor
_UNSERVED = object()
# set on the request when a token named a company a firm's install does not
# serve (api_token_refusal reads it)
_COMPANY_NOT_NAMED = "slowbooks.company_not_named"


def _names_a_company(scope) -> bool:
    wanted = _COMPANY_HEADER.lower().encode("latin-1")
    return any(name == wanted for name, _value in scope.get("headers") or [])


def _company_on_a_firms_install(scope, company):
    """The company a request with no sign-in works in on an install with a
    firm profile (#1961), where a caller who has not signed in is told
    nothing of any company, its file's name included.

    Such a caller never chooses a company: the company header, and a
    company an earlier sign-in left in the cookie, are ignored, and every
    answer comes from the company the server was started for (the sign-in
    routes open none at all). An API token still names its company in the
    header, since a token is looked up where it is asked for; but a header
    that names no company this server serves is not refused with its own
    answer (that would say which names exist): the request goes on as one
    whose token matches nothing. Nothing changes on an install with no
    firm profile."""
    from app.routes import firm as _firm

    if not _firm.on():
        return company
    bearer = any(
        name == b"authorization" and value[:7].lower() == b"bearer "
        for name, value in scope.get("headers") or []
    )
    if not bearer:
        return None
    if company is _UNSERVED:
        scope[_COMPANY_NOT_NAMED] = True
        return None
    return company


def _request_company(scope, session):
    """The company file a request works in: the one its session chose, or,
    for an API token's request (no sign-in), the one its
    X-SlowBooks-Company header names, where the token is then looked up.
    None is the company the server was started for.

    A request with no sign-in whose header is given more than once, blank,
    not a company file's name, or names a company this server does not
    serve now gets _UNSERVED, and is refused: it is never answered from
    the company the server was started for instead. A header naming that
    company is honored. A signed-in session ignores the header; a request
    with no sign-in that carries the header or a token follows these rules
    whatever company its cookie chose."""
    from app.services import served_companies
    from app.services.company_service import safe_company_filename

    chosen = served_companies.chosen_file(session)
    if session.get("authenticated") is True:
        return chosen
    wanted = _COMPANY_HEADER.lower().encode("latin-1")
    headers = scope.get("headers") or []
    given = [value for name, value in headers if name == wanted]
    if not given:
        # A token's request with no header is the started company's, even
        # when its cookie chose another company before any sign-in (the
        # sign-in screen's choice is for the person signing in, not for a
        # token, which is looked up where it is asked for).
        bearer = any(
            name == b"authorization" and value[:7].lower() == b"bearer "
            for name, value in headers
        )
        return None if bearer else chosen
    if len(given) > 1:
        return _UNSERVED
    filename = given[0].decode("latin-1").strip()
    if not filename or safe_company_filename(filename) != filename:
        return _UNSERVED
    if filename == served_companies.started_file():
        return None
    chosen = served_companies.chosen_file({served_companies.SESSION_FILE_KEY: filename})
    return _UNSERVED if chosen is None else chosen


# ---- Middleware stack ----
# Registered here, as one ordered block, because every constraint below is
# about ORDER and Starlette resolves order by registration sequence: the
# LAST add_middleware call is the OUTERMOST layer (runs first on the way in,
# last on the way out). Registering innermost-first, the resulting stack is,
# outermost to innermost:
#
#   HTTPS redirect -> CORS -> security headers -> session cookie
#     -> acting-user context -> auth gate -> gzip -> routes
#
# Why this order:
#   - HTTPS redirect outermost: a plain-HTTP request is promoted before any
#     cookie is parsed or the app is touched. A no-op behind a TLS proxy.
#   - CORS outside the auth gate: a browser preflight (OPTIONS) is sent
#     WITHOUT credentials, so if it reached require_session it would be
#     answered 401 with no Access-Control-Allow-* headers — breaking every
#     cross-origin call after a successful login. It must be answered by
#     CORSMiddleware before auth. The allow-list is unchanged; credentials
#     still never combine with a wildcard origin.
#   - Security headers outside the auth gate: so the gate's own 401/403/503
#     refusals (unauthenticated, role refusal, CompanyUnavailable) still
#     carry CSP, X-Frame-Options, nosniff, Referrer-Policy and HSTS.
#     _set_if_unset means a route that already chose a stricter value (the
#     portal's Referrer-Policy: no-referrer) still wins, since routes run
#     inside this layer.
#   - SessionMiddleware outside the gate and ActingUserContextMiddleware:
#     both read the session (request.session / scope["session"]), which it
#     populates.
#   - ActingUserContextMiddleware outside the gate: it sets the acting-user
#     and served-company contextvars before require_session opens the
#     company and before any route runs.
#   - gzip innermost: it only needs to compress route payloads; the gate's
#     short refusals are tiny and need no compression.
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)
app.add_middleware(BaseHTTPMiddleware, dispatch=require_session)
app.add_middleware(ActingUserContextMiddleware)
app.add_middleware(
    SessionMiddleware,
    secret_key=get_session_secret(),
    session_cookie="slowbooks_session",
    max_age=60 * 60 * 24 * 30,
    same_site="strict",
    # Cookie carries the Secure flag whenever HTTPS is enforced. Tied to the
    # same env var as the redirect middleware so the two stay in lockstep:
    # if the app insists on HTTPS, the session cookie must too.
    https_only=FORCE_HTTPS,
)
app.add_middleware(BaseHTTPMiddleware, dispatch=security_headers)
# Wildcard origins with credentials is a CSRF amplifier. Default to just
# localhost; override with ALLOWED_ORIGINS env var (comma-separated) for
# a custom LAN hostname like http://slowbooks.local:3001.
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOW_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Outermost: promote plain HTTP to HTTPS before anything else sees the
# request. Behind a TLS-terminating proxy this is a no-op.
if FORCE_HTTPS:
    app.add_middleware(HTTPSRedirectMiddleware)

# Phase 9.7: Auth routes MUST be included (they're exempt from the session gate)
app.include_router(auth_routes.router)
app.include_router(oidc_routes.router)
# the firm profile's sign-in (#1961): under /api/auth/, each route checks
# the session itself and answers 404 on an install with no firm profile
app.include_router(firm_routes.router)
app.include_router(firm_companies_routes.router)
app.include_router(firm_conversion_routes.router)

# Original API routes
app.include_router(dashboard.router)
app.include_router(accounts.router)
app.include_router(classes_routes.router)
app.include_router(jobs_routes.router)
app.include_router(preferences_routes.router)
app.include_router(cost_codes_routes.router)
app.include_router(job_costing_routes.cost_types_router)
app.include_router(cost_categories_routes.router)
app.include_router(job_costing_routes.equipment_router)
app.include_router(job_costing_routes.job_costs_router)
app.include_router(nonprofit_routes.router)
app.include_router(construction_routes.router)
app.include_router(trade_packages_routes.router)
app.include_router(change_orders_routes.router)
app.include_router(field_tickets_routes.router)
app.include_router(billing_schedules_routes.router)
app.include_router(leases_routes.router)
app.include_router(pay_applications_routes.router)
app.include_router(lien_waivers_routes.router)
app.include_router(incoming_lien_waivers_routes.router)
app.include_router(incoming_lien_waivers_routes.notices_router)
app.include_router(donors_routes.router)
app.include_router(in_kind_routes.router)
app.include_router(fx_routes.router)
app.include_router(fixed_assets_routes.router)
app.include_router(migration_routes.router)
app.include_router(opening_balances_routes.router)
# before customers.router so /past* is not swallowed by /{customer_id} (#436)
app.include_router(customers_past.router)
app.include_router(customers.router)
app.include_router(vendors.router)
app.include_router(items.router)
app.include_router(inventory_adjustments.router)
app.include_router(invoices.router)
app.include_router(estimates.router)
app.include_router(payments.router)
app.include_router(sales_receipts.router)
app.include_router(banking.router)
app.include_router(reports.router)
app.include_router(settings.router)
app.include_router(iif.router)

# Phase 1: Foundation
app.include_router(audit.router)
app.include_router(email_log_routes.router)
app.include_router(search.router)
# Phase 2: Accounts Payable
app.include_router(purchase_orders.router)
app.include_router(bills.router)
app.include_router(bill_payments.router)
app.include_router(credit_memos.router)
app.include_router(vendor_credits.router)
# Phase 3: Productivity
app.include_router(recurring.router)
app.include_router(memorized.router)
app.include_router(collections_routes.router)
app.include_router(automatic_emails_routes.router)
app.include_router(batch_payments.router)
# Phase 4: Communication & Export
app.include_router(csv_routes.router)
app.include_router(uploads.router)
# Phase 5: Advanced Integration
app.include_router(bank_import.router)
app.include_router(simplefin.router)
app.include_router(mercury.router)
app.include_router(ledgersync.router)
app.include_router(users_routes.router)
app.include_router(api_tokens_routes.router)
app.include_router(switchboard_routes.router)
app.include_router(whoami_routes.router)
app.include_router(packs_routes.router)
app.include_router(tax.router)
app.include_router(backups.router)
app.include_router(company_file_routes.router)
app.include_router(accountants_copy_routes.router)
app.include_router(reclassify_routes.router)
app.include_router(system_routes.router)
app.include_router(office_serving_routes.router)
app.include_router(support_routes.router)
# Phase 6: Ambitious
app.include_router(companies.router)
app.include_router(employees.router)
app.include_router(payroll.router)
app.include_router(payroll.opening_employee_router)  # opening YTD (#433)
# Phase 7: Online Payments
app.include_router(provider_payments.router)
app.include_router(stripe_invoicing.router)
app.include_router(provider_payments.legacy_stripe_router)
app.include_router(public.router)
# Print pages at a real address for the desktop's document windows (#823)
app.include_router(print_tokens_routes.router)
app.include_router(print_tokens_routes.page_router)
# Phase 8: QuickBooks Online
# Phase 9: Analytics (real-time business intelligence)
app.include_router(analytics.router)
# Phase 9: Forum Bug Fixes & Missing Features
app.include_router(journal.router)
app.include_router(deposits.router)
app.include_router(transfers.router)
app.include_router(cc_charges.router)
app.include_router(expenses.router)
app.include_router(checks.router)
# Phase 10: Quick Wins + Medium Effort Features
app.include_router(bank_rules.router)
app.include_router(budgets.router)
app.include_router(attachments.router)
# what happened to each document, in sentences (#894)
app.include_router(activity_routes.router)
app.include_router(email_templates.router)
# the saved invoice messages, chosen on the invoice form (#392)
app.include_router(invoice_messages_routes.router)
app.include_router(payment_terms_routes.router)
# Phase 11: Saved Reports (inventory endpoints live on the items router)
app.include_router(saved_reports.router)

# Tier 1: Onboarding, time entries, PTO management
app.include_router(time_entries.router)
app.include_router(pto.router)

# Tier 2: Advanced deductions, garnishments, and tax forms UI
app.include_router(deductions.router)
app.include_router(benefits.router)
app.include_router(union_payroll_routes.router)
app.include_router(union_labor_rate_routes.router)
app.include_router(local_tax_routes.router)
app.include_router(certified_payroll_routes.router)  # #1654 piece 5
app.include_router(brokerage_routes.router)  # #1696
app.include_router(tax_forms.router)

# Tier 3: Employee onboarding workflows + self-service portal
app.include_router(onboarding.router)
app.include_router(portal.router)
app.include_router(document_audit_routes.router)
app.include_router(reseller_permits_routes.router)
app.include_router(ocr_routes.router)

# Register audit log hooks
register_audit_hooks(SessionLocal)

# Static files.
static_dir = Path(__file__).parent / "static"


# The uploads folder is not served. Before 2.18.0 every company's logo,
# attachments and employee documents were files there, one folder for every
# company, published at /static/uploads/ like the app's own scripts — and
# /static/ needs no sign-in, so a W-4 was one guessable URL away from anyone
# who could reach the server. Each company now keeps its files in its own
# database and serves them through signed-in routes; the folder is left on
# disk (the upgrade copies from it, and other companies may still need it)
# but nothing reads it over HTTP.
#
# The route below answers 404 for the literal /static/uploads/ prefix, but a
# route only matches that one spelling — StaticFiles resolves the request path
# itself, so /static//uploads/<file> and /static/css/%2e%2e/uploads/<file>
# slipped past the route and the mount served the file with 200. The real
# defence is the mount: resolve the request against the static directory
# and refuse it if it lands inside <static>/uploads, whatever spelling got it
# there. The route stays as belt-and-braces for the common path.
class _UploadsHiddenStaticFiles(StaticFiles):
    """A /static mount that never serves anything under the uploads folder."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The one folder that must stay unreachable, as its resolved real path
        # with the filesystem's case folding — normcase so a request for
        # UPLOADS matches uploads on macOS/Windows; realpath so symlinks and
        # the parent's real location are accounted for. Computed once; it is
        # the same folder for the life of the mount even if it does not exist
        # yet (realpath still normalises a missing path).
        self._uploads_prefix = os.path.normcase(
            os.path.realpath(os.path.join(str(self.directory), "uploads"))
        )

    def lookup_path(self, path):
        try:
            full_path, stat_result = super().lookup_path(path)
        except (OSError, ValueError):
            # A name the filesystem can't hold (on Windows ':' or one of
            # < > ? * " |) is not a file here: a 404, not a 500 (2.26.0 gate,
            # W-31). Starlette catches only FileNotFoundError and
            # NotADirectoryError.
            return "", None
        if full_path and self._inside_uploads(
            os.path.normcase(os.path.realpath(full_path))
        ):
            return "", None
        return full_path, stat_result

    def _inside_uploads(self, resolved: str) -> bool:
        """Whether a resolved real path is the uploads folder or inside it."""
        if resolved == self._uploads_prefix or resolved.startswith(
            self._uploads_prefix + os.sep
        ):
            return True
        # A case-insensitive filesystem (macOS, Windows) opens UPLOADS as
        # uploads, but normcase folds case on Windows only and realpath keeps
        # the spelling asked for, so the string test above misses it on a
        # Mac. Ask the filesystem instead: walk from the file up to the
        # static root and compare each folder's identity with the uploads
        # folder's. A few stats per asset, and none when the folder is gone.
        try:
            uploads_stat = os.stat(self._uploads_prefix)
        except OSError:
            return False
        root = os.path.normcase(os.path.realpath(str(self.directory)))
        here = resolved
        while here.startswith(root):
            try:
                if os.path.samestat(os.stat(here), uploads_stat):
                    return True
            except OSError:
                return False
            parent = os.path.dirname(here)
            if parent == here:
                return False
            here = parent
        return False


@app.api_route(
    "/static/uploads/{rest:path}", methods=["GET", "HEAD"], include_in_schema=False
)
async def _uploads_folder_is_not_served(rest: str):
    return JSONResponse(status_code=404, content={"detail": "Not Found"})


app.mount(
    "/static", _UploadsHiddenStaticFiles(directory=str(static_dir)), name="static"
)

# SPA entry point
index_path = Path(__file__).parent.parent / "index.html"


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return FileResponse(static_dir / "favicon.ico")


# The service worker for "install as an app" (static/sw.js). It is served from
# the site root, not /static/, because a worker's scope is its own folder: from
# /static/ it could not cover the app. Service-Worker-Allowed is stated anyway,
# and no-cache makes a browser look for a new copy on each visit.
#
# The worker keeps the offline page and its icon in a cache named by VERSION.
# The file on disk says 'dev'; here it becomes a digest of those two files, so
# an upgrade that changes the offline page changes /sw.js too, a browser
# installs the new worker, and the new copies replace the old cache.
_SW_SHELL = ("offline.html", "img/pwa-icon-192.png")
_SW_VERSION_LINE = "const VERSION = 'dev';"


def _service_worker_source() -> str:
    import hashlib

    source = (static_dir / "sw.js").read_text(encoding="utf-8")
    digest = hashlib.sha256()
    for name in _SW_SHELL:
        digest.update((static_dir / name).read_bytes())
    stamped = f"const VERSION = '{digest.hexdigest()[:16]}';"
    return source.replace(_SW_VERSION_LINE, stamped, 1)


# Not in the desktop app's own window: pywebview's page at http://127.0.0.1
# is a secure context, so a worker would register there too, and the desktop
# app has nothing to install. A 404 makes register() fail there, and makes a
# browser drop a worker an earlier build registered when it next checks.
@app.get("/sw.js", include_in_schema=False)
async def service_worker(request: Request):
    from app.routes.auth import _desktop_window

    if _desktop_window(request):
        return PlainTextResponse(
            "Not Found", status_code=404, headers={"Cache-Control": "no-store"}
        )
    return Response(
        _service_worker_source(),
        media_type="text/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
    )


# robots.txt allows crawling on purpose. Every response says
# "X-Robots-Tag: noindex" (security_headers), and the major search engines
# only see that on a page they are allowed to fetch: a page robots.txt
# blocks is never re-read, so an address already listed stays in the results
# as a bare link (Google Search Central, "Block search indexing with
# noindex"). Allowing the fetch lets a listed page drop out when it is next
# crawled and keeps new ones out. Answered before the auth gate with no
# database or company touched; the same file in Server Edition, encrypted
# or locked companies included.
_ROBOTS_TXT = (
    "# SlowBooks Pro: every page this server sends carries\n"
    f"# X-Robots-Tag: {_NO_INDEX}, which a search engine reads only on a\n"
    "# page it may fetch, so crawling is allowed and listing is not.\n"
    "User-agent: *\n"
    "Allow: /\n"
)


@app.api_route("/robots.txt", methods=["GET", "HEAD"], include_in_schema=False)
async def robots_txt():
    return PlainTextResponse(_ROBOTS_TXT)


@app.get("/health")
async def health_check():
    """Liveness probe. Always on, no auth. Used by load balancers,
    k8s probes, and uptime monitors."""
    answer = {"status": "ok", "version": app.version}
    # The name the desktop launcher gave this server, so it knows its own from
    # another on the same port (#1712). Not a secret; absent everywhere else.
    instance = os.environ.get("SLOWBOOKS_SERVER_INSTANCE")
    if instance:
        answer["instance"] = instance
    # The copy the Server Edition install set up to serve the office says so
    # (#1961): the desktop app on the same computer asks, to show "this
    # computer serves the office" in place of its own copies of the books.
    # The sidebar says Server Edition to anyone already.
    if (
        os.environ.get("SLOWBOOKS_SERVER_MODE") == "1"
        and os.environ.get("SLOWBOOKS_OFFICE_HOST") == "1"
    ):
        answer["served"] = True
    return answer


@app.get("/")
async def serve_index(request: Request):
    from html import escape

    from app.routes.auth import page_app_icon_urls

    urls = page_app_icon_urls(request)
    if not urls:
        return FileResponse(str(index_path))
    html = index_path.read_text(encoding="utf-8")
    manifest = escape(urls["app_manifest_url"], quote=True)
    touch = escape(urls["app_touch_icon_url"], quote=True)
    html = html.replace(
        '<link rel="manifest" href="/static/manifest.webmanifest" '
        'crossorigin="use-credentials">',
        f'<link rel="manifest" href="{manifest}" crossorigin="use-credentials">',
        1,
    )
    html = html.replace(
        '<link rel="apple-touch-icon" sizes="180x180" '
        'href="/static/img/apple-touch-icon.png">',
        f'<link rel="apple-touch-icon" sizes="180x180" href="{touch}">',
        1,
    )
    return HTMLResponse(html)


@app.get("/analytics")
async def serve_analytics_redirect():
    """Backwards-compat: old /analytics bookmarks land on the SPA hash route.

    The analytics UI is now integrated inline as #/analytics inside the
    main SPA shell (see app/static/js/analytics.js). Anyone hitting the
    bare path gets redirected to the same feature.
    """
    from fastapi.responses import RedirectResponse

    return RedirectResponse(url="/#/analytics", status_code=307)


# ---------------------------------------------------------------------------
# OpenAPI: declare the auth the API actually enforces.
#
# components.securitySchemes was empty and there was no top-level `security`,
# so the spec described an API that needs no credentials — while every
# operation behind it returns 401 without a bearer token. That matters
# specifically because llms.txt and ai/agents-template.md tell agents to
# "discover endpoints from the spec; do not guess paths": a client generated
# from the spec emitted no Authorization header and 401'd on every call.
#
# Applied globally, with the genuinely public routes exempted so the document
# stays truthful in both directions.
# ---------------------------------------------------------------------------
_PUBLIC_FOR_SPEC = {"/", "/health", "/openapi.json", "/analytics", "/favicon.ico"}
_PUBLIC_PREFIXES_FOR_SPEC = ("/api/auth/", "/pay/", "/portal/", "/print/", "/static/")


def _custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema

    from fastapi.openapi.utils import get_openapi

    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    schema.setdefault("components", {})["securitySchemes"] = {
        "BearerToken": {
            "type": "http",
            "scheme": "bearer",
            "description": (
                "Scoped API token from Settings -> API Tokens, sent as "
                "`Authorization: Bearer sbp_...`. Session cookies from "
                "POST /api/auth/login are accepted equivalently."
            ),
        }
    }
    schema["security"] = [{"BearerToken": []}]

    for path, item in schema.get("paths", {}).items():
        if path in _PUBLIC_FOR_SPEC or path.startswith(_PUBLIC_PREFIXES_FOR_SPEC):
            for operation in item.values():
                if isinstance(operation, dict):
                    operation["security"] = []

    app.openapi_schema = schema
    return schema


app.openapi = _custom_openapi
