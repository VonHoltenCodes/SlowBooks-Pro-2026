# ============================================================================
# SlowBooks Pro — Analytics API
# Built 2026-04-14; integrated 2026-04-15; enhanced 2026-04-15 (Phase 1).
#
# Read-only endpoints powered by AnalyticsEngine. Every endpoint accepts a
# period window via either:
#   * `?period=month|quarter|year` (MTD / QTD / YTD); on a period calendar
#     (#1504) also `period` (PTD) and `fiscal_quarter` (fiscal QTD)
#   * explicit `?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`
# Explicit dates override `period`. Defaults to MTD.
#
# Plus /export.csv which dumps the full snapshot as a flat CSV for
# spreadsheet-loving accountants.
# ============================================================================

import csv
import io
import time
from datetime import date, datetime, timezone
from typing import Optional, Tuple
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import Field

from app.services.terminology import said
from app.schemas.common import StrictModel
from sqlalchemy.orm import Session

from app import EDITION_NAME
from app.database import get_db
from app.services import fiscal_calendar as fc
from app.services.fiscal_year import fiscal_calendar, fiscal_year_start
from app.routes._roles import require_admin
from app.services.rate_limit import limiter
from app.services.analytics import AnalyticsEngine
from app.services.csv_export import _csv_safe as _shared_csv_safe
from app.services.ai_service import (
    AIProviderError,
    CLOUDFLARE_ACCOUNT_ID_RE,
    PROVIDERS as AI_PROVIDERS,
    generate_insights as ai_generate_insights,
    provider_list as ai_provider_list,
    call_with_tools,
    validate_worker_url,
)
from app.services.ai_tools import TOOLS as AI_TOOLS, call_tool
from app.services.ai_actions import (
    ACTIONS as AI_ACTIONS,
    list_actions as ai_list_actions,
    run_action as ai_run_action,
)
from app.services.crypto import decrypt_value, encrypt_value, is_encrypted
from app.services.settings_service import get_all_settings, set_setting

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


# ---------------------------------------------------------------------------
# Pydantic schema for PUT /ai-config
# ---------------------------------------------------------------------------


class AIConfigUpdate(StrictModel):
    provider: Optional[str] = None
    model: Optional[str] = None
    api_key: Optional[str] = Field(
        None,
        description=(
            "Omit to keep the stored key. A non-empty value replaces it "
            "(stored encrypted, never returned). An empty string removes it."
        ),
    )
    cloudflare_account_id: Optional[str] = None
    worker_url: Optional[str] = None
    endpoint_url: Optional[str] = None


# ---------------------------------------------------------------------------
# CSV safety helper — prevents spreadsheet formula injection
# ---------------------------------------------------------------------------


def _csv_safe(value: str) -> str:
    """Prefix formula-injection trigger characters with a literal apostrophe.

    Spreadsheet apps (Excel, LibreOffice, Google Sheets) interpret cells that
    start with =, +, -, @, TAB, or CR as formulas. Prefixing with ' causes
    them to be treated as plain text without altering the displayed value.
    Same rule as the shared CSV writer (a plain signed number is left alone).
    """
    return _shared_csv_safe(str(value))


# The refusal for a fiscal quarter on a year without quarters (#1504).
NO_FISCAL_QUARTERS = (
    "A fiscal quarter does not apply: this company's fiscal year is 13 "
    "four-week periods, which has no quarters. Choose period to date or year "
    "to date instead."
)
PERIOD_HELP = (
    "month, quarter or year (to date; mtd, qtd and ytd also work). On a "
    "period fiscal calendar also period (the fiscal period to date, the "
    "default there) and fiscal_quarter (not on 13 four-week periods). "
    "Default: month to date."
)


def _resolve_period(
    period: Optional[str],
    start_date: Optional[date],
    end_date: Optional[date],
    db: Optional[Session] = None,
) -> Tuple[date, date, str]:
    """Resolve period name or explicit dates to `(start, end, label)`.

    Explicit start/end dates take precedence. If only one is provided the
    other defaults to a sensible bound. If neither is provided the named
    period (month/quarter/year, case-insensitive, mtd/qtd/ytd also OK) is
    resolved. Default is month-to-date.

    On a period calendar (#1504) two more names apply, and no name means
    the first: ``period`` (``ptd``), the fiscal period to date, and
    ``fiscal_quarter`` (``fqtd``), the fiscal quarter to date, refused with
    a sentence on 13 four-week periods, which have no quarters. On months
    they are unknown names and read as month-to-date, as before.
    """
    today = date.today()
    # "year" is the company's fiscal year when one is set (#444); without a
    # session (direct callers in tests) it is the calendar year.
    fy_start = (
        fiscal_year_start(db, today) if db is not None else date(today.year, 1, 1)
    )

    if start_date or end_date:
        s = start_date or fy_start
        e = end_date or today
        return s, e, "custom"

    cal = fiscal_calendar(db) if db is not None else None
    if cal is not None and cal.is_weeks:
        p = (period or "period").strip().lower()
        if p in ("period", "ptd"):
            return fc.period_to_date(cal, today)[0], today, "period"
        if p in ("fiscal_quarter", "fqtd"):
            for _, q_start, q_end in fc.quarters(cal, today) or ():
                if q_start <= today <= q_end:
                    return q_start, today, "fiscal_quarter"
            raise HTTPException(status_code=422, detail=NO_FISCAL_QUARTERS)

    p = (period or "month").strip().lower()
    if p in ("month", "mtd"):
        return today.replace(day=1), today, "month"
    if p in ("quarter", "qtd"):
        q_start_month = ((today.month - 1) // 3) * 3 + 1
        return today.replace(month=q_start_month, day=1), today, "quarter"
    if p in ("year", "ytd"):
        return fy_start, today, "year"
    # Unrecognised: fall back to MTD, report the label we actually used.
    return today.replace(day=1), today, "month"


# ---------------------------------------------------------------------------
# Read endpoints
# ---------------------------------------------------------------------------


@router.get("/dashboard")
def get_dashboard(
    period: Optional[str] = Query(None, description=PERIOD_HELP),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
):
    """Complete analytics snapshot — the page-load payload.

    The `period` window applies to revenue_by_customer and
    expenses_by_category. All other metrics are time-windowed by their own
    semantics (trend = last 12 months, aging = open balances as of today,
    cash_forecast = next 90 days).
    """
    s, e, label = _resolve_period(period, start_date, end_date, db)
    payload = AnalyticsEngine(db).get_dashboard(start_date=s, end_date=e)
    payload["period"] = {
        "name": label,
        "start": s.isoformat(),
        "end": e.isoformat(),
    }
    note = _revenue_trend_note(db)
    if note:
        payload["revenue_trend_note"] = note
    return payload


def _revenue_trend_note(db: Session) -> Optional[str]:
    """The trend's caption in construction mode, where a WIP schedule can be
    posted: the same words as the dashboard's Monthly Revenue card (#805)."""
    from app.services.dashboard_widgets import (
        MONTHLY_REVENUE_WIP_NOTE,
        PERIOD_REVENUE_WIP_NOTE,
    )
    from app.services.terminology import terms_from_db

    if not terms_from_db(db).is_construction:
        return None
    if fiscal_calendar(db).is_weeks:
        return PERIOD_REVENUE_WIP_NOTE
    return MONTHLY_REVENUE_WIP_NOTE


@router.get("/revenue")
def get_revenue(
    period: Optional[str] = Query(None, description=PERIOD_HELP),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
):
    """Revenue by customer (windowed) + 12-month trend."""
    s, e, label = _resolve_period(period, start_date, end_date, db)
    engine = AnalyticsEngine(db)
    out = {
        "period": {"name": label, "start": s.isoformat(), "end": e.isoformat()},
        "by_customer": engine.revenue_by_customer(s, e),
        "trend": engine.revenue_trend(),
    }
    note = _revenue_trend_note(db)
    if note:
        out["trend_note"] = note
    return out


@router.get("/expenses")
def get_expenses(
    period: Optional[str] = Query(None, description=PERIOD_HELP),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
):
    """Expense breakdown by account number (windowed)."""
    s, e, label = _resolve_period(period, start_date, end_date, db)
    return {
        "period": {"name": label, "start": s.isoformat(), "end": e.isoformat()},
        "by_category": AnalyticsEngine(db).expenses_by_category(s, e),
    }


@router.get("/cash-flow")
def get_cash_flow(
    days: int = Query(90, ge=7, le=365),
    db: Session = Depends(get_db),
):
    """Cash forecast + DSO + A/R and A/P aging."""
    engine = AnalyticsEngine(db)
    return {
        "forecast": engine.cash_forecast(days),
        "dso": engine.dso(),
        "ar_aging": engine.ar_aging(),
        "ap_aging": engine.ap_aging(),
    }


@router.get("/profitability")
def get_profitability(db: Session = Depends(get_db)):
    """Customer profitability (lifetime paid revenue for now)."""
    return AnalyticsEngine(db).customer_profit()


# ---------------------------------------------------------------------------
# CSV export
# ---------------------------------------------------------------------------


@router.get("/export.csv")
def export_csv(
    request: Request,
    period: Optional[str] = Query(None, description=PERIOD_HELP),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
):
    """Dump the full analytics snapshot as a flat CSV.

    One row per (section, key, subkey, value) tuple. Loads into Excel,
    Google Sheets, or any BI tool without ceremony.
    """
    s, e, label = _resolve_period(period, start_date, end_date, db)

    # Single DB round-trip for all metrics (reviewer fix: was 8 separate calls)
    snap = AnalyticsEngine(db).get_dashboard(start_date=s, end_date=e)

    company_settings = get_all_settings(db)
    company_name = (company_settings.get("company_name") or "").strip() or "My Company"

    buf = io.StringIO()
    writer = csv.writer(buf)

    # Branded header — written as comment-style rows above the data table.
    # Excel/Sheets will treat them as text rows above the headerline. The
    # _csv_safe wrapping prevents formula-injection on company_name.
    writer.writerow([f"# {EDITION_NAME} — Analytics Snapshot"])
    writer.writerow([f"# Company: {_csv_safe(company_name)}"])
    writer.writerow([f"# Period: {label} ({s.isoformat()} to {e.isoformat()})"])
    writer.writerow([f"# Generated: {datetime.now(timezone.utc).isoformat()}"])
    writer.writerow([])  # blank separator

    writer.writerow(["section", "key", "subkey", "value"])

    writer.writerow(["period", "name", "", label])
    writer.writerow(["period", "start", "", s.isoformat()])
    writer.writerow(["period", "end", "", e.isoformat()])

    # the headline figures, on the ledger basis the page and the PDF show
    totals = snap.get("totals") or {}
    for key in ("revenue", "expenses", "net_income"):
        writer.writerow(["totals", key, "ledger", f"{float(totals.get(key) or 0):.2f}"])
    margin = totals.get("margin_pct")
    writer.writerow(
        [
            "totals",
            "margin_pct",
            "ledger",
            "" if margin is None else f"{float(margin):.1f}",
        ]
    )

    for customer, revenue in (snap.get("revenue_by_customer") or {}).items():
        writer.writerow(
            ["revenue_by_customer", _csv_safe(customer), "", f"{revenue:.2f}"]
        )

    for month, total in (snap.get("revenue_trend") or {}).items():
        writer.writerow(["revenue_trend", _csv_safe(month), "", f"{total:.2f}"])

    for category, amount in (snap.get("expenses_by_category") or {}).items():
        writer.writerow(
            ["expenses_by_category", _csv_safe(category), "", f"{amount:.2f}"]
        )

    for bucket, by_customer in (snap.get("ar_aging") or {}).items():
        for customer, amount in (by_customer or {}).items():
            writer.writerow(["ar_aging", bucket, _csv_safe(customer), f"{amount:.2f}"])

    for bucket, by_vendor in (snap.get("ap_aging") or {}).items():
        for vendor, amount in (by_vendor or {}).items():
            writer.writerow(["ap_aging", bucket, _csv_safe(vendor), f"{amount:.2f}"])

    dso = snap.get("dso")
    writer.writerow(["dso", "days", "", "" if dso is None else f"{float(dso):.2f}"])

    for entry in snap.get("cash_forecast") or []:
        writer.writerow(
            [
                "cash_forecast",
                entry["date"],
                "collections",
                f"{entry['collections']:.2f}",
            ]
        )
        writer.writerow(
            ["cash_forecast", entry["date"], "payments", f"{entry['payments']:.2f}"]
        )
        writer.writerow(["cash_forecast", entry["date"], "net", f"{entry['net']:.2f}"])

    for customer, info in (snap.get("customer_profit") or {}).items():
        writer.writerow(
            ["customer_profit", _csv_safe(customer), "", f"{info['revenue']:.2f}"]
        )

    filename = f"slowbooks-analytics-{date.today().isoformat()}.csv"
    # The shared CSV helper: the byte-order mark Excel needs, and "inline"
    # for the desktop shell, which saves the file itself.
    from app.routes.csv import _csv_response

    return _csv_response(buf.getvalue(), filename, request)


@router.get("/export.pdf")
def export_pdf(
    period: Optional[str] = Query(None, description=PERIOD_HELP),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
):
    """Render the full analytics snapshot as a print-ready PDF.

    Uses WeasyPrint (already a project dep) via `pdf_service.
    generate_analytics_pdf`. Honors the same period/date params as
    every other analytics endpoint.
    """
    # Lazy import so test environments without weasyprint don't choke
    # on `from app.routes import analytics`.
    from app.services.pdf_service import generate_analytics_pdf

    s, e, label = _resolve_period(period, start_date, end_date, db)
    engine = AnalyticsEngine(db)
    dashboard = engine.get_dashboard(start_date=s, end_date=e)

    period_meta = {"name": label, "start": s.isoformat(), "end": e.isoformat()}
    company_settings = get_all_settings(db)

    pdf_bytes = generate_analytics_pdf(dashboard, period_meta, company_settings)
    filename = f"slowbooks-analytics-{date.today().isoformat()}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ===========================================================================
# AI Insights — Phase 9.5
#
# Configuration lives in the `settings` table under well-known keys:
#   ai_provider          — machine id (grok / groq / cloudflare / anthropic /
#                          openai / gemini)
#   ai_model             — user-editable model string
#   ai_api_key           — FERNET-ENCRYPTED api key (never returned raw)
#   ai_cloudflare_account_id — only populated when provider == cloudflare
#   ai_api_key_provider  — the provider the key was entered for; it is sent
#                          to that provider only (2.22.1 gate, NEW-46)
#
# The /ai-config endpoints treat the key as write-only: GET never returns
# it, and PUT only touches it when a non-empty string is supplied (empty
# string = "keep existing").
# ===========================================================================


# Settings keys — kept in one place so we don't typo them.
_AI_PROVIDER_KEY = "ai_provider"
_AI_MODEL_KEY = "ai_model"
_AI_API_KEY = "ai_api_key"  # STORED ENCRYPTED
_AI_CF_ACCOUNT_KEY = "ai_cloudflare_account_id"
_AI_WORKER_URL_KEY = "ai_worker_url"  # HTTPS-only, validated
_AI_ENDPOINT_URL_KEY = "ai_endpoint_url"  # custom provider: HTTPS-only, validated
# The provider the stored key was entered for (2.22.1 gate, NEW-46). A key
# is one company's credential: it is sent to that provider only. Picking
# another provider used to send it to the new one (OpenAI was sent an
# Anthropic key by the Test button); now the other provider has no key
# until one is entered for it, and switching back finds the key again.
_AI_KEY_PROVIDER = "ai_api_key_provider"

# A key saved before 2.22.1 carries no provider. The provider picked now is
# not evidence: the old behaviour moved keys between providers, and a
# fallback to it still sent an OpenAI key left under Gemini to Google (gate
# round 2, W-1 / NEW-51). Its provider is read from the audit log instead:
# the provider in effect when the key was last written. Without that, a
# vendor's own prefix says whose it is; and otherwise it is nobody's, sent
# nowhere, until its key is entered again.
_AI_KEY_PREFIXES = (
    ("sk-ant-", "anthropic"),
    ("xai-", "grok"),
    ("gsk_", "groq"),
    ("AIza", "gemini"),
)
# A Custom endpoint on a vendor's own host takes that vendor's key: it is
# going home (round 2, NEW-52: Custom at api.anthropic.com/v1 lost its key).
_AI_VENDOR_HOSTS = {
    "anthropic": "api.anthropic.com",
    "grok": "api.x.ai",
    "groq": "api.groq.com",
    "gemini": "generativelanguage.googleapis.com",
}
# Recorded for a key whose provider cannot be told: no provider's.
_KEY_OWNER_UNKNOWN = "?"


def _decrypt_key(encrypted_key: str) -> str:
    try:
        return decrypt_value(encrypted_key) if encrypted_key else ""
    except Exception:
        # Master key rotated or row tampered with — treat as no-key.
        return ""


def _owner_from_audit(db: Session) -> Optional[str]:
    """The provider in effect when the stored key was last written, from
    the audit log's rows for the two settings; _KEY_OWNER_UNKNOWN when the
    log can't tell (below); None when it holds no such write. A key
    re-encrypted by the rewrap tool counts as written then."""
    from itertools import groupby

    from app.models.audit import AuditLog
    from app.models.settings import Settings

    ids = dict(
        db.query(Settings.key, Settings.id)
        .filter(Settings.key.in_((_AI_PROVIDER_KEY, _AI_API_KEY)))
        .all()
    )
    key_id, provider_id = ids.get(_AI_API_KEY), ids.get(_AI_PROVIDER_KEY)
    if key_id is None:
        return None
    rows = (
        db.query(
            AuditLog.timestamp,
            AuditLog.record_id,
            AuditLog.new_values,
            AuditLog.save_id,
        )
        .filter(
            AuditLog.table_name == "settings",
            AuditLog.record_id.in_([i for i in (provider_id, key_id) if i]),
        )
        .order_by(AuditLog.timestamp, AuditLog.id)
        .all()
    )

    # A save's rows are contiguous and share a timestamp, but within a save
    # their order is the session's, not the save's: a key inserted for the
    # first time is logged ahead of its own provider. So a second that holds
    # one provider write and one key write is one save (the commonest save:
    # a provider picked and its key entered together). A second that holds
    # more is several saves; the key's provider is then the one in effect
    # before it, unless a different provider is written straight after it,
    # which may have been its own save's or the next one's. That can't be
    # told, so the key is nobody's (gate round 3, NEW-54: a script's Custom
    # key and its switch to OpenAI in one second read as OpenAI's).
    # A row written since 2.33.1 names its save (save_id): its save's rows
    # are the rows with that id, whatever second each was stamped in, and
    # the rule above stays for the rows from before, which name none.
    def save_of(r):
        return ("save", r[3]) if r[3] else ("second", r[0])

    provider, owner = "", None
    for _save, second in groupby(rows, key=save_of):
        second = [
            (rid, v)
            for _t, rid, v, _s in second
            if isinstance(v, dict) and "value" in v
        ]
        ps = [
            (i, v["value"] or "")
            for i, (rid, v) in enumerate(second)
            if rid == provider_id
        ]
        ks = [(i, v["value"]) for i, (rid, v) in enumerate(second) if rid == key_id]
        if ks:
            at, written = ks[-1]
            before = [p for i, p in ps if i < at]
            after = [p for i, p in ps if i > at]
            in_effect = before[-1] if before else provider
            if not written:
                owner = None
            elif len(ps) <= 1 and len(ks) == 1:
                owner = ps[0][1] if ps else provider
            elif not after or after[0] == in_effect:
                owner = in_effect
            else:
                owner = _KEY_OWNER_UNKNOWN
        if ps:
            provider = ps[-1][1]
    return owner or None


def _key_provider(db: Session, settings: dict, api_key: str) -> str:
    """The provider the stored key belongs to (see _AI_KEY_PROVIDER):
    recorded with it since 2.22.1; for an older key, from the audit log,
    else its vendor's prefix, else nobody (_KEY_OWNER_UNKNOWN)."""
    recorded = settings.get(_AI_KEY_PROVIDER, "") or ""
    if recorded or not api_key:
        return recorded
    owner = _owner_from_audit(db)
    if owner and owner != _KEY_OWNER_UNKNOWN:
        return owner
    current = settings.get(_AI_PROVIDER_KEY, "") or ""
    for prefix, vendor in _AI_KEY_PREFIXES:
        if api_key.startswith(prefix):
            host = urlparse(settings.get(_AI_ENDPOINT_URL_KEY, "") or "").hostname
            if current == "custom" and host == _AI_VENDOR_HOSTS.get(vendor):
                return current
            return vendor
    return _KEY_OWNER_UNKNOWN


def _require_model(cfg: dict) -> None:
    """A model chosen, or a 400 that says so. There is no built-in default
    any more (#254): the page lists the provider's models and the company
    picks one."""
    if not (cfg.get("model") or "").strip():
        provider = cfg.get("provider") or ""
        label = getattr(AI_PROVIDERS.get(provider), "label", provider)
        raise HTTPException(
            status_code=400,
            detail=f"No model chosen for {label}. Pick one in Settings → "
            "AI Insights (the list comes from the provider), then Test.",
        )


def _require_key(cfg: dict) -> None:
    """A provider chosen and its own key saved, or a 400 that says which
    is missing (gate round 2, W-2: a provider with no key of its own was
    called "not configured")."""
    provider = cfg.get("provider") or ""
    if not provider:
        raise HTTPException(
            status_code=400,
            detail="AI provider not configured. Set one in Settings → AI Insights.",
        )
    if not cfg.get("api_key"):
        label = getattr(AI_PROVIDERS.get(provider), "label", provider)
        raise HTTPException(
            status_code=400,
            detail=f"No API key saved for {label}. Enter its key in Settings → "
            "AI Insights, then Test.",
        )


def _ai_error_detail(exc: AIProviderError) -> str:
    """Extract a user-safe message from an AIProviderError without leaking
    traceback or chained-exception details to the API response.

    AIProviderError messages are constructed as plain strings with the API
    key already redacted and provider response text capped at 500 chars
    (see ai_service.call_provider). We pull the message via .args[0]
    instead of str(exc) so CodeQL's stack-trace-exposure analysis can see
    that the exception object itself doesn't flow into the response body.
    """
    msg = (
        exc.args[0]
        if exc.args and isinstance(exc.args[0], str)
        else "AI provider error"
    )
    return msg[:500]


# Tiny in-process cache so the UI can poll without hammering paid APIs.
# Keyed by (company, provider, model, period_name) → (expiry_epoch, payload_dict).
# Cache TTL is 10 minutes. Cleared on config changes.
_AI_CACHE: dict = {}
_AI_CACHE_TTL_SECONDS = 600


def _clear_ai_cache():
    _AI_CACHE.clear()


def _require_provider_extras(provider: str, cfg: dict) -> None:
    """Raise 400 if a provider needs extra config that isn't set.

    Keeps the "Cloudflare needs account_id / Worker gateway needs worker_url"
    checks in one place so test_ai_config / ai_insights / ai_query all
    enforce the same rules.
    """
    if provider == "cloudflare" and not cfg.get("cloudflare_account_id"):
        raise HTTPException(
            status_code=400,
            detail="Cloudflare provider requires cloudflare_account_id",
        )
    if provider == "cloudflare_worker" and not cfg.get("worker_url"):
        raise HTTPException(
            status_code=400,
            detail=(
                "Cloudflare Worker gateway requires worker_url — deploy "
                "cloudflare/worker.js in your own account first, then "
                "paste the printed Worker URL into AI settings"
            ),
        )
    if provider == "custom" and not cfg.get("endpoint_url"):
        raise HTTPException(
            status_code=400,
            detail=(
                "Custom provider requires endpoint_url — paste the OpenAI-"
                "compatible base URL in AI settings"
            ),
        )


def _read_ai_config(db: Session) -> dict:
    """Read the current AI config from settings, decrypting the key."""
    settings = get_all_settings(db)
    provider = settings.get(_AI_PROVIDER_KEY, "") or ""
    api_key = _decrypt_key(settings.get(_AI_API_KEY, "") or "")
    if api_key and _key_provider(db, settings, api_key) != provider:
        api_key = ""  # another provider's key is never sent (NEW-46)
    return {
        "provider": provider,
        "model": settings.get(_AI_MODEL_KEY, "") or "",
        "api_key": api_key,
        "cloudflare_account_id": settings.get(_AI_CF_ACCOUNT_KEY, "") or "",
        "worker_url": settings.get(_AI_WORKER_URL_KEY, "") or "",
        "endpoint_url": settings.get(_AI_ENDPOINT_URL_KEY, "") or "",
    }


@router.get("/ai-config")
def get_ai_config(db: Session = Depends(get_db)):
    """Return AI config suitable for display — NEVER the raw API key.

    The UI uses `has_api_key` to know whether to show a "key saved ✓"
    indicator vs prompting for input.
    """
    settings = get_all_settings(db)
    raw_key = settings.get(_AI_API_KEY, "") or ""
    provider = settings.get(_AI_PROVIDER_KEY, "") or ""
    key_provider = _key_provider(db, settings, _decrypt_key(raw_key)) if raw_key else ""
    unknown = key_provider == _KEY_OWNER_UNKNOWN
    return {
        "provider": provider,
        "model": settings.get(_AI_MODEL_KEY, "") or "",
        "cloudflare_account_id": settings.get(_AI_CF_ACCOUNT_KEY, "") or "",
        "worker_url": settings.get(_AI_WORKER_URL_KEY, "") or "",
        "endpoint_url": settings.get(_AI_ENDPOINT_URL_KEY, "") or "",
        # a key saved for this provider; the page shows "saved" only then
        "has_api_key": bool(raw_key) and key_provider == provider,
        # which provider the saved key is for (never the key itself)
        "api_key_provider": "" if unknown else key_provider,
        # a key saved before 2.22.1 whose provider can't be told: sent to
        # none until a key is entered (the page says so)
        "api_key_unmatched": unknown,
        "api_key_encrypted": is_encrypted(raw_key),
        "providers": ai_provider_list(),
    }


@router.put("/ai-config")
def put_ai_config(
    payload: AIConfigUpdate,
    request: Request,
    db: Session = Depends(get_db),
):
    """Update AI provider / model / key / account_id.

    The administrator's, like every company setting: the key is a
    company-wide credential, and the endpoint receives the dashboard's
    figures when anyone runs an analysis (a bookkeeper could point it at
    any public address).

    If `api_key` is omitted or empty, the existing encrypted value is
    kept. If present and non-empty, it is encrypted with Fernet before
    being stored.
    """
    require_admin(request)
    provider = (payload.provider or "").strip().lower()
    if provider and provider not in AI_PROVIDERS:
        raise HTTPException(
            status_code=400,
            detail=said(
                "Unknown AI provider '{}'. Valid: {}",
                provider,
                sorted(AI_PROVIDERS.keys()),
            ),
        )

    model = (payload.model or "").strip()
    account_id = (payload.cloudflare_account_id or "").strip()
    worker_url_raw = (payload.worker_url or "").strip()
    endpoint_url_raw = (payload.endpoint_url or "").strip()

    # SSRF guard #1: CF account_id must be exactly 32 hex chars.
    if account_id and not CLOUDFLARE_ACCOUNT_ID_RE.fullmatch(account_id):
        raise HTTPException(
            status_code=400,
            detail="cloudflare_account_id must be exactly 32 lowercase hex characters",
        )

    # SSRF + MITM guard #2: worker_url must pass validate_worker_url().
    # That function enforces https://, blocks private/loopback IPs,
    # rejects embedded credentials, and strips query/fragment.
    if worker_url_raw:
        try:
            worker_url = validate_worker_url(worker_url_raw)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    else:
        worker_url = ""

    # SSRF + MITM guard #3 (custom provider): same validation as worker_url.
    # A generic OpenAI-compatible endpoint is just as dangerous to point at
    # an internal address, so it gets the identical treatment.
    if endpoint_url_raw:
        try:
            endpoint_url = validate_worker_url(endpoint_url_raw)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    else:
        endpoint_url = ""

    new_api_key = payload.api_key
    # Absent (None) means "don't change". An explicit empty string means
    # "remove the stored key": a credential that cannot be cleared through
    # the API is a poor property for a credential (2.9.0 gate, skytech).
    # The Settings page only sends api_key when the field was typed into,
    # or when the user clicked Remove — never a blank round-trip.
    should_update_key = isinstance(new_api_key, str) and new_api_key.strip() != ""
    should_clear_key = isinstance(new_api_key, str) and new_api_key.strip() == ""

    # A key saved before its provider was recorded is bound now, to the
    # provider it was saved and used with, before the provider can change
    # under it (NEW-46).
    current = get_all_settings(db)
    stored = current.get(_AI_API_KEY, "") or ""
    # (not when this save replaces or removes the key: the new key's
    # provider is written below, once)
    if (
        stored
        and not current.get(_AI_KEY_PROVIDER)
        and not (should_update_key or should_clear_key)
    ):
        set_setting(
            db, _AI_KEY_PROVIDER, _key_provider(db, current, _decrypt_key(stored))
        )

    set_setting(db, _AI_PROVIDER_KEY, provider)
    set_setting(db, _AI_MODEL_KEY, model)
    set_setting(db, _AI_CF_ACCOUNT_KEY, account_id)
    set_setting(db, _AI_WORKER_URL_KEY, worker_url)
    set_setting(db, _AI_ENDPOINT_URL_KEY, endpoint_url)
    if should_update_key:
        encrypted = encrypt_value(new_api_key.strip())
        set_setting(db, _AI_API_KEY, encrypted)
        set_setting(db, _AI_KEY_PROVIDER, provider)
    elif should_clear_key:
        set_setting(db, _AI_API_KEY, "")
        set_setting(db, _AI_KEY_PROVIDER, "")

    db.commit()
    _clear_ai_cache()

    # Return the same shape as GET so the client can refresh its state
    # from a single round-trip.
    return get_ai_config(db)


class AIModelsRequest(StrictModel):
    """What the Settings page has in its boxes right now, saved or not: the
    provider picked, a key typed and not yet saved, the provider's extras.
    Each overrides the saved value; nothing here is stored."""

    provider: Optional[str] = None
    api_key: Optional[str] = None
    cloudflare_account_id: Optional[str] = None
    worker_url: Optional[str] = None
    endpoint_url: Optional[str] = None


def _list_models_for(db: Session, overrides: dict) -> dict:
    cfg = _read_ai_config(db)  # its api_key is the saved provider's own (NEW-46)
    saved_provider = cfg.get("provider") or ""
    for k, v in overrides.items():
        if isinstance(v, str) and v.strip():
            cfg[k] = v.strip()
    provider = cfg.get("provider") or ""
    if not provider:
        raise HTTPException(
            status_code=400,
            detail="Pick a provider first, then list its models.",
        )
    if provider not in AI_PROVIDERS:
        raise HTTPException(
            status_code=400, detail=said("Unknown AI provider: {}", provider)
        )
    # a typed key is the form's; the saved one counts only for the provider
    # it was saved with (a provider picked in the form but not saved yet has
    # no key of its own)
    typed = (overrides.get("api_key") or "").strip()
    saved = cfg.get("api_key") if provider == saved_provider else ""
    key = typed or saved or ""
    if not key:
        raise HTTPException(
            status_code=400,
            detail=(
                f"No API key saved for {AI_PROVIDERS[provider].label}. Enter its "
                "key, then Refresh models"
            ),
        )
    _require_provider_extras(provider, cfg)
    from app.services.ai_service import list_models

    try:
        models = list_models(
            provider,
            key,
            account_id=cfg.get("cloudflare_account_id") or None,
            worker_url=cfg.get("worker_url") or None,
            endpoint_url=cfg.get("endpoint_url") or None,
        )
    except AIProviderError as e:
        raise HTTPException(status_code=502, detail=_ai_error_detail(e))
    return {
        "provider": provider,
        "provider_label": AI_PROVIDERS[provider].label,
        "models": models,
    }


@router.get("/ai-models")
def get_ai_models(request: Request, db: Session = Depends(get_db)):
    """The models the configured provider offers, from the provider itself
    (#254): what the Settings page's model picker lists. Uses the saved key,
    which is sent only to its own provider; the administrator's, like the
    key. Returns `{provider, provider_label, models: [{id, label}]}`."""
    require_admin(request)
    return _list_models_for(db, {})


@router.post("/ai-models")
def post_ai_models(
    payload: AIModelsRequest, request: Request, db: Session = Depends(get_db)
):
    """The same list for what the Settings page holds now — the provider
    picked and a key typed but not yet saved (gate round 1, NEW-56 / W-4: a
    first key could not reach the list, since Save asked for a model and the
    list asked for a saved key). Nothing in the body is stored."""
    require_admin(request)
    return _list_models_for(db, payload.model_dump())


@router.post("/ai-config/test")
@limiter.limit("20/minute")
def test_ai_config(request: Request, db: Session = Depends(get_db)):
    """Smoke-test the configured AI provider with a trivial prompt.

    Used by the Settings modal's "Test" button to validate the key
    without running the full dashboard-analysis prompt (which is
    expensive on paid APIs). The administrator's, as the settings are.
    """
    require_admin(request)
    cfg = _read_ai_config(db)
    provider = cfg.get("provider") or ""
    api_key = cfg.get("api_key") or ""

    _require_key(cfg)
    _require_provider_extras(provider, cfg)

    spec = AI_PROVIDERS[provider]
    _require_model(cfg)
    model = cfg["model"]

    try:
        # Smallest possible round-trip: ask for a one-word reply.
        from app.services.ai_service import call_provider

        text = call_provider(
            provider_key=provider,
            api_key=api_key,
            model=model,
            system="You are a connectivity check. Reply with exactly one word.",
            user='Reply with the word "ok" and nothing else.',
            account_id=cfg.get("cloudflare_account_id") or None,
            worker_url=cfg.get("worker_url") or None,
            endpoint_url=cfg.get("endpoint_url") or None,
        )
    except AIProviderError as e:
        # AIProviderError messages already have the key redacted; use the
        # helper to avoid passing the exception object to the response.
        raise HTTPException(status_code=502, detail=_ai_error_detail(e))

    return {
        "provider": provider,
        "provider_label": spec.label,
        "model": model,
        "reply": text.strip()[:200],
        "tested_at": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/ai-insights")
@limiter.limit("10/minute")
def ai_insights(
    request: Request,
    period: Optional[str] = Query(None, description=PERIOD_HELP),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    force: bool = Query(False, description="Bypass the 10-minute cache"),
    db: Session = Depends(get_db),
):
    """Run the configured AI provider over the current dashboard snapshot.

    Returns `{insights, provider, provider_label, model, generated_at, cached}`.
    Caches per (provider, model, period_name) for 10 minutes unless
    `force=true` is supplied.
    """
    cfg = _read_ai_config(db)
    provider = cfg.get("provider") or ""
    api_key = cfg.get("api_key") or ""

    _require_key(cfg)
    _require_provider_extras(provider, cfg)

    _require_model(cfg)
    model = cfg["model"]

    s, e, label = _resolve_period(period, start_date, end_date, db)

    # Cache check
    # the company's too: a Server Edition server serves several (#358)
    from app.database import current_url

    cache_key = (current_url(), provider, model, label, s.isoformat(), e.isoformat())
    now = time.time()
    if not force and cache_key in _AI_CACHE:
        expiry, cached_payload = _AI_CACHE[cache_key]
        if now < expiry:
            return {**cached_payload, "cached": True}

    # Build the dashboard + prompt
    engine = AnalyticsEngine(db)
    dashboard = engine.get_dashboard(start_date=s, end_date=e)
    dashboard["period"] = {"name": label, "start": s.isoformat(), "end": e.isoformat()}

    settings = get_all_settings(db)
    company_name = settings.get("company_name") or ""

    try:
        result = ai_generate_insights(
            provider_key=provider,
            api_key=api_key,
            model=model,
            dashboard=dashboard,
            company_name=company_name,
            account_id=cfg.get("cloudflare_account_id") or None,
            worker_url=cfg.get("worker_url") or None,
            endpoint_url=cfg.get("endpoint_url") or None,
        )
    except AIProviderError as e:
        raise HTTPException(status_code=502, detail=_ai_error_detail(e))

    payload = {
        **result,
        "period": {"name": label, "start": s.isoformat(), "end": e.isoformat()},
        "cached": False,
    }
    _AI_CACHE[cache_key] = (now + _AI_CACHE_TTL_SECONDS, payload)
    return payload


# ===========================================================================
# AI Predefined Analyses — replaces free-form chat with curated dropdown
# actions. Each action pre-fetches its data via app/services/ai_tools.py
# and sends a one-shot prompt (no tool calling) so it works on every
# provider — including Groq, whose Llama models intermittently emit the
# legacy <function=...> syntax that breaks server-side tool-call parsing.
# ===========================================================================


@router.get("/ai-actions")
def list_ai_actions(db: Session = Depends(get_db)):
    """List the curated AI analysis actions, grouped by category for the
    UI dropdown. No secrets, no per-row LLM calls — purely catalogue.
    The labels are written in the business words ("Unpaid invoices
    summary", "Customers & Sales"); the dropdown says them in the
    company's."""
    from app.services.terminology import terms_from_db

    terms = terms_from_db(db)
    groups = ai_list_actions()
    if terms.is_nonprofit:
        groups = [
            {
                **g,
                "category": terms.text(g["category"]),
                "actions": [
                    {**a, "label": terms.text(a["label"])} for a in g["actions"]
                ],
            }
            for g in groups
        ]
    return {"groups": groups}


@router.post("/ai-actions/{action_key}")
@limiter.limit("20/minute")
def run_ai_action(
    request: Request,
    action_key: str,
    period: Optional[str] = Query(None, description=PERIOD_HELP),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: Session = Depends(get_db),
):
    """Run one curated analysis: fetch data + LLM narrative.

    Returns `{action_key, label, category, analysis, data, provider, model,
    period}`.
    """
    if action_key not in AI_ACTIONS:
        raise HTTPException(
            status_code=404,
            detail=said("Unknown analysis action '{}'.", action_key),
        )

    cfg = _read_ai_config(db)
    provider = cfg.get("provider") or ""
    api_key = cfg.get("api_key") or ""

    _require_key(cfg)
    _require_provider_extras(provider, cfg)

    _require_model(cfg)
    model = cfg["model"]

    # Period is only meaningful for actions that declared uses_period=True;
    # actions that don't use it just ignore the dates. Always resolve so
    # the response can echo back what window the user was looking at.
    s, e, label = _resolve_period(period, start_date, end_date, db)

    try:
        result = ai_run_action(
            action_key=action_key,
            db=db,
            period_start=s,
            period_end=e,
            provider=provider,
            model=model,
            api_key=api_key,
            account_id=cfg.get("cloudflare_account_id") or None,
            worker_url=cfg.get("worker_url") or None,
            endpoint_url=cfg.get("endpoint_url") or None,
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=502, detail=_ai_error_detail(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)[:200])

    return {
        **result,
        "period": {"name": label, "start": s.isoformat(), "end": e.isoformat()},
    }


# ===========================================================================
# AI Q&A with Tool Calling — Phase 9.5b (legacy; UI replaced by ai-actions)
# ===========================================================================


@router.post("/ai-query")
@limiter.limit("10/minute")
def ai_query(
    request: Request,
    question: str = Query(..., description="User question"),
    db: Session = Depends(get_db),
):
    """Answer arbitrary business questions using tool-calling LLM.

    The LLM calls tools like search_bills, list_customers, etc. to gather
    data, then synthesizes an answer. Max 8 tool calls per question.

    Returns {provider, model, final_response, tool_calls, call_count, success}.
    """
    cfg = _read_ai_config(db)
    provider = cfg.get("provider") or ""
    api_key = cfg.get("api_key") or ""

    _require_key(cfg)
    _require_provider_extras(provider, cfg)

    _require_model(cfg)
    model = cfg["model"]

    # Build tool executor that captures DB session
    def tool_exec(tool_name: str, **params):
        return call_tool(tool_name, db, **params)

    try:
        result = call_with_tools(
            provider_key=provider,
            api_key=api_key,
            model=model,
            user_question=question,
            tools=AI_TOOLS,
            tool_executor=tool_exec,
            account_id=cfg.get("cloudflare_account_id") or None,
            worker_url=cfg.get("worker_url") or None,
            endpoint_url=cfg.get("endpoint_url") or None,
            max_calls=8,
        )
    except AIProviderError as e:
        raise HTTPException(status_code=502, detail=_ai_error_detail(e))

    return result
