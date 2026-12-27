# ============================================================================
# SlowBooks Pro — AI Insights service (Phase 9.5)
#
# Runs the analytics dashboard through an LLM and returns a structured
# "3 observations / 3 risks / 3 recommendations" report. Six providers
# are hardcoded with sensible April-2026 defaults; users can override the
# model string per provider from the UI so they're not stuck when the
# vendors inevitably rename everything next quarter.
#
# Providers (endpoints as each vendor documented them in April 2026;
# docs/features.md says which have run against a live key):
#   * grok        — xAI, OpenAI-compat,    https://api.x.ai/v1
#   * groq        — Groq LPU cloud, OpenAI-compat, https://api.groq.com/openai/v1
#                   (GENEROUS free tier)
#   * cloudflare  — Cloudflare Workers AI, OpenAI-compat, account-scoped URL
#                   (10k neurons/day free)
#   * anthropic   — Claude native /v1/messages
#   * openai      — OpenAI /v1/chat/completions
#   * gemini      — Google generativelanguage.googleapis.com generateContent
#                   (Flash models free)
#   * custom       — any OpenAI-compatible /v1/chat/completions endpoint
#                   (user-supplied base URL, HTTPS-only, SSRF-guarded)
#
# Every network call goes through httpx with a timeout: 60 seconds, three
# minutes for a model that thinks before it answers. API keys
# are passed in from the caller — this module has no database access and
# never logs key material.
# ============================================================================

from __future__ import annotations

import ipaddress
import json
import logging
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

# Cloudflare account IDs are exactly 32 lowercase hex chars.
# Validate before interpolating into URLs to prevent SSRF.
CLOUDFLARE_ACCOUNT_ID_RE = re.compile(r"[a-f0-9]{32}")

# Hosts that must never be accepted as a user-supplied Worker URL.
_BLOCKED_WORKER_HOSTS = {
    "localhost",
    "ip6-localhost",
    "ip6-loopback",
    "broadcasthost",
    "0.0.0.0",
}

# Max length for a user-supplied URL (defense against absurd inputs).
_MAX_WORKER_URL_LEN = 2048


def validate_worker_url(url: str) -> str:
    """Validate + normalise a user-supplied Cloudflare Worker URL.

    Security guarantees enforced here (every one of these is a mitigation
    for a real attack we care about):

      * **MITM**: only `https://` accepted. Plain HTTP, `file://`,
        `javascript:`, `ftp://`, `gopher://` etc. are rejected outright,
        so a tampered network path cannot downgrade or redirect the
        request to cleartext or a non-HTTP scheme.
      * **SSRF**: hostnames that resolve to (or literally *are*) loopback,
        link-local, private, multicast, unspecified, or reserved ranges
        are rejected. So is `localhost` and friends. A compromised
        SlowBooks install can't be pointed at `http://127.0.0.1:5000/admin`
        or the AWS metadata service at `169.254.169.254`.
      * **Credential leakage**: embedded userinfo (`https://user:pw@host`)
        is rejected — we never want a password fragment flowing through
        our settings table or error messages.
      * **Injection**: control characters, whitespace inside the URL,
        and otherwise unparseable inputs are rejected before the URL is
        interpolated into anything.
      * **DoS**: max length 2048 chars.

    Returns the normalised URL (scheme + host [+ port] + path). If the
    caller supplied no path, `/v1/chat/completions` is appended so the
    result is directly usable as an OpenAI-compat chat endpoint.

    Raises ``ValueError`` on any violation. The error message is safe to
    surface to the client — it never echoes back the full URL when a
    secret is involved.
    """
    if not isinstance(url, str) or not url:
        raise ValueError("worker_url must be a non-empty string")

    url = url.strip()
    if len(url) > _MAX_WORKER_URL_LEN:
        raise ValueError(f"worker_url too long (max {_MAX_WORKER_URL_LEN})")

    # Reject any control chars / whitespace mid-URL before parsing.
    for ch in url:
        if ord(ch) < 0x20 or ch in (" ", "\t", "\r", "\n"):
            raise ValueError("worker_url contains whitespace or control characters")

    try:
        parsed = urlparse(url)
    except Exception as exc:  # noqa: BLE001 — urlparse is famously lenient
        # ValueError is a user-facing string (safe_message); the parser's
        # text is not ours to show (issue #111).
        raise ValueError("worker_url is not a parseable URL") from exc

    # --- Scheme: HTTPS only, no exceptions (MITM protection) --------------
    if parsed.scheme != "https":
        raise ValueError(
            "worker_url must use the https:// scheme (plain http or other "
            "schemes are rejected to protect against MITM/downgrade attacks)"
        )

    # --- No embedded credentials ------------------------------------------
    if parsed.username or parsed.password:
        raise ValueError("worker_url must not contain embedded credentials")

    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError("worker_url must include a hostname")

    # --- Blocklisted host names -------------------------------------------
    if host in _BLOCKED_WORKER_HOSTS or host.endswith(".localhost"):
        raise ValueError(f"worker_url host '{host}' is not allowed")

    # --- Raw IP? block private/loopback/reserved ranges (SSRF) ------------
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_unspecified
            or ip_obj.is_reserved
        ):
            raise ValueError(
                f"worker_url host '{host}' is a private, loopback, "
                "link-local, multicast, or reserved address"
            )
    else:
        # DNS hostname — basic character sanity check.
        if not re.fullmatch(r"[a-z0-9._-]+", host):
            raise ValueError(f"worker_url host '{host}' contains invalid characters")
        if ".." in host or host.startswith(".") or host.endswith("."):
            raise ValueError(f"worker_url host '{host}' is malformed")
        # Resolve and re-check every answer against the private/reserved ranges.
        # Without this a name like rebind.attacker.com pointing at
        # 169.254.169.254 (cloud metadata) or 127.0.0.1 would sail past the
        # IP-literal block above. (Residual TOCTOU: the outbound request
        # re-resolves later; this raises the bar at config-save time. Resolution
        # failure is left non-fatal — the hardened client + provider allowlist
        # still gate the actual call.)
        import socket

        try:
            infos = socket.getaddrinfo(host, None)
        except OSError:
            infos = []
        for info in infos:
            resolved = info[4][0]
            try:
                rip = ipaddress.ip_address(resolved)
            except ValueError:
                continue
            if (
                rip.is_private
                or rip.is_loopback
                or rip.is_link_local
                or rip.is_multicast
                or rip.is_unspecified
                or rip.is_reserved
            ):
                raise ValueError(
                    f"worker_url host '{host}' resolves to a private/reserved "
                    f"address ({resolved}) — refusing (SSRF guard)"
                )

    # --- Port sanity ------------------------------------------------------
    port = parsed.port  # urlparse already validates this returns int or None
    if port is not None and (port < 1 or port > 65535):
        raise ValueError(f"worker_url port '{port}' out of range")

    # --- Path normalisation -----------------------------------------------
    path = parsed.path or ""
    if not path or path == "/":
        path = "/v1/chat/completions"

    port_part = f":{port}" if port is not None else ""
    # Query/fragment are intentionally stripped — we never carry arbitrary
    # user-controlled query params into an outbound HTTP request.
    return f"https://{host}{port_part}{path}"


DEFAULT_TIMEOUT = 60.0  # seconds
# A model that thinks before it answers can take minutes over a long think
# at the ceiling below.
REASONING_TIMEOUT = 180.0
MAX_TOKENS = 1024
# OpenAI's reasoning models, and Claude from the Claude 5 line on, spend
# their thinking out of the same token budget as the answer, so 1024 can
# run out before a word of the answer is written. It is a ceiling, billed
# only as used. Every other provider gets it too (_thinks_first): Groq,
# Grok, Cloudflare, Gemini and a custom endpoint serve thinking models
# under names this app cannot read.
REASONING_MAX_TOKENS = 8192
TEMPERATURE = 0.3  # low — we want grounded analysis, not creative writing

_OPENAI_REASONING_PREFIXES = ("gpt-5", "gpt-6", "o1", "o3", "o4")


def _is_openai_reasoning_model(model: str) -> bool:
    return (model or "").startswith(_OPENAI_REASONING_PREFIXES)


# claude-<family>-<major>-...: Claude Sonnet 5.5 thinks before it answers
# unless told otherwise (a request with no `thinking` field runs with
# adaptive thinking); Claude Sonnet 4.6, Haiku 4.5 and earlier do not. The
# older claude-3-... names do not match and are all below 5.
_CLAUDE_MAJOR = re.compile(r"^claude-[a-z]+-(\d+)")


def _claude_thinks_by_default(model: str) -> bool:
    m = _CLAUDE_MAJOR.match(model or "")
    return bool(m) and int(m.group(1)) >= 5


def _thinks_first(provider_key: str, model: str) -> bool:
    """True for a model that spends thinking out of the answer's budget,
    or that may: OpenAI's and Claude's are told by their names; any other
    provider's model is taken to (a reasoning model on Groq, Grok,
    Cloudflare or Gemini, or behind a custom endpoint, is named as its
    host pleases), so it is given the room and the time. Both are
    ceilings: a model that does not think uses neither."""
    if provider_key == "openai":
        return _is_openai_reasoning_model(model)
    if provider_key == "anthropic":
        return _claude_thinks_by_default(model)
    return True


def _timeout_for(provider_key: str, model: str) -> float:
    return REASONING_TIMEOUT if _thinks_first(provider_key, model) else DEFAULT_TIMEOUT


def _ran_out_of_tokens(body: Dict[str, Any]) -> bool:
    """True when a reply stopped at the token limit: OpenAI-style
    `finish_reason: length`, Claude's `stop_reason: max_tokens`, or
    Gemini's `finishReason: MAX_TOKENS`."""
    if isinstance(body, dict) and body.get("stop_reason") == "max_tokens":
        return True
    try:
        if body["choices"][0].get("finish_reason") == "length":
            return True
    except (KeyError, IndexError, TypeError, AttributeError):
        pass
    try:
        return body["candidates"][0].get("finishReason") == "MAX_TOKENS"
    except (KeyError, IndexError, TypeError, AttributeError):
        return False


def _refused(body: Dict[str, Any]) -> bool:
    """True when Claude declined to answer (`stop_reason: refusal`)."""
    return isinstance(body, dict) and body.get("stop_reason") == "refusal"


def _explain_no_answer(provider_key: str, body: Dict[str, Any]) -> None:
    """A reply with no answer in it, when the reply says why: raise that."""
    if _ran_out_of_tokens(body):
        raise AIProviderError(
            f"{provider_key}: the model reached its output limit before writing an "
            "answer. Try again, or pick a smaller or non-reasoning model."
        )
    if _refused(body):
        raise AIProviderError(f"{provider_key}: the model declined to answer.")


# ---------------------------------------------------------------------------
# Provider registry
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ProviderSpec:
    """Static metadata about a supported AI provider."""

    key: str  # machine id used in settings + UI
    label: str  # human-readable name for the UI
    wire_format: str  # "openai" | "anthropic" | "gemini"
    docs_url: str  # where users go to get a key
    free_tier_hint: str  # 1-line description for the UI
    # No built-in model list and no built-in default (#254, 2.22.2): the
    # Settings page lists what the provider offers today, from the
    # provider's own models endpoint (list_models below), once a key is
    # entered, and a company chooses from that. The lists shipped here
    # before went stale between releases (xAI retired every model the Grok
    # picker offered on 2026-05-15; the Claude picker offered a legacy
    # Haiku in a release named "Claude's current models").
    needs_account_id: bool = False  # Cloudflare direct REST
    needs_worker_url: bool = False  # Self-hosted CF Worker gateway
    needs_endpoint_url: bool = False  # generic OpenAI-compatible endpoint (custom)


PROVIDERS: Dict[str, ProviderSpec] = {
    # Claude and Grok come first, side by side: the two agents SlowBooks is
    # built for (#200). The settings page pre-selects the first one on an
    # install that hasn't chosen yet.
    "anthropic": ProviderSpec(
        key="anthropic",
        label="Anthropic Claude",
        wire_format="anthropic",
        docs_url="https://console.anthropic.com/",
        free_tier_hint="Paid only (no free tier)",
    ),
    "grok": ProviderSpec(
        key="grok",
        label="xAI Grok",
        wire_format="openai",
        docs_url="https://console.x.ai/",
        free_tier_hint="$25 promotional credit on signup",
    ),
    "groq": ProviderSpec(
        key="groq",
        label="Groq (LPU Cloud)",
        wire_format="openai",
        docs_url="https://console.groq.com/keys",
        free_tier_hint="Free tier with generous rate limits — no credit card",
        # Conservative list — verify against
    ),
    "cloudflare": ProviderSpec(
        key="cloudflare",
        label="Cloudflare Workers AI (direct)",
        wire_format="openai",
        docs_url="https://dash.cloudflare.com/profile/api-tokens",
        free_tier_hint="10,000 neurons/day free — requires CF API token",
        needs_account_id=True,
        # Subset of CF's catalogue — full list at
    ),
    "cloudflare_worker": ProviderSpec(
        key="cloudflare_worker",
        label="Cloudflare Worker Gateway (self-hosted)",
        wire_format="openai",
        docs_url="https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/tree/main/cloudflare",
        free_tier_hint=(
            "Deploy cloudflare/worker.js in your own CF account — "
            "real API credentials stay in Cloudflare, SlowBooks Pro only "
            "holds a shared secret"
        ),
        needs_worker_url=True,
    ),
    "openai": ProviderSpec(
        key="openai",
        label="OpenAI",
        wire_format="openai",
        docs_url="https://platform.openai.com/api-keys",
        free_tier_hint="Paid only (no free tier)",
    ),
    "gemini": ProviderSpec(
        key="gemini",
        label="Google Gemini",
        wire_format="gemini",
        docs_url="https://aistudio.google.com/app/apikey",
        free_tier_hint="Free tier for Flash models via AI Studio",
    ),
    "custom": ProviderSpec(
        key="custom",
        label="Custom (OpenAI-compatible)",
        wire_format="openai",
        docs_url="",
        free_tier_hint=(
            "Point SlowBooks Pro at any OpenAI-compatible chat endpoint on the "
            "public internet. Paste the base URL (e.g. https://api.example.com/v1) — "
            "/chat/completions is appended automatically. HTTPS only; "
            "localhost, LAN and other private addresses are refused (SSRF guard), "
            "so a model running on this machine needs a public HTTPS front."
        ),
        needs_endpoint_url=True,
    ),
}


def provider_list() -> list:
    """Return provider metadata in a UI-friendly shape (no secrets)."""
    return [
        {
            "key": p.key,
            "label": p.label,
            "docs_url": p.docs_url,
            "free_tier_hint": p.free_tier_hint,
            "needs_account_id": p.needs_account_id,
            "needs_worker_url": p.needs_worker_url,
            "needs_endpoint_url": p.needs_endpoint_url,
        }
        for p in PROVIDERS.values()
    ]


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------


SYSTEM_PROMPT = (
    "You are a senior financial analyst reviewing a small business's "
    "bookkeeping snapshot. Your job is to produce a short, actionable "
    "executive brief using ONLY the numbers in the data provided. "
    "Do not make up figures. Be specific — cite customer names, account "
    "codes, and dollar amounts from the data. Keep the total response "
    "under 400 words. Format as three sections: Observations, Risks, "
    "Recommendations. Use 3 bullet points per section."
)


def _top_agers(aging: Dict[str, Dict[str, float]], n: int = 3) -> list:
    """Return the top N names from an aging dict sorted by total balance."""
    totals = {}
    for bucket, by_name in (aging or {}).items():
        for name, amount in (by_name or {}).items():
            totals[name] = totals.get(name, 0.0) + float(amount or 0)
    return sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:n]


def build_insights_prompt(dashboard: Dict[str, Any], company_name: str = "") -> str:
    """Turn a dashboard dict into a structured analyst prompt."""
    revenue_by_customer = dashboard.get("revenue_by_customer", {}) or {}
    expenses_by_category = dashboard.get("expenses_by_category", {}) or {}
    revenue_trend = dashboard.get("revenue_trend", {}) or {}
    ar_aging = dashboard.get("ar_aging", {}) or {}
    ap_aging = dashboard.get("ap_aging", {}) or {}
    cash_forecast = dashboard.get("cash_forecast", []) or []
    dso = dashboard.get("dso")  # None: nothing paid in the last 30 days (NEW-80)

    # One basis for the headline figures — the ledger's, as the Profit &
    # Loss counts them (2.22.3 gate, NEW-73 / W-2: revenue was the paid
    # invoices and expenses the ledger, so a company with journal-entry
    # income and no invoices read "Net income $-468" in a month its P&L
    # had at $2,032). Revenue by customer stays a paid-basis section.
    totals = dashboard.get("totals", {}) or {}
    total_revenue = float(totals.get("revenue") or 0)
    total_expenses = float(totals.get("expenses") or 0)
    net_income = float(totals.get("net_income") or 0)
    margin_pct = totals.get("margin_pct")
    margin_line = (
        f"Margin:      {float(margin_pct):.1f}%"
        if margin_pct is not None
        else "Margin:      n/a (no revenue in the period)"
    )

    # Top revenue customers
    top_customers = sorted(
        revenue_by_customer.items(), key=lambda kv: kv[1], reverse=True
    )[:5]
    # Top expense categories
    top_expenses = sorted(
        expenses_by_category.items(), key=lambda kv: kv[1], reverse=True
    )[:5]
    # Top agers
    worst_ar = _top_agers(ar_aging, 3)
    worst_ap = _top_agers(ap_aging, 3)

    # 90-day forecast summary — first, middle, last buckets
    forecast_summary = ""
    if cash_forecast:
        first = cash_forecast[0]
        last = cash_forecast[-1]
        forecast_summary = (
            f"90-day forecast: starting at ${first.get('net', 0):,.0f} net "
            f"(collections ${first.get('collections', 0):,.0f} − "
            f"payments ${first.get('payments', 0):,.0f}), "
            f"ending at ${last.get('net', 0):,.0f} net."
        )

    # Revenue trend line
    trend_lines = [
        f"  {month}: ${float(val or 0):,.0f}"
        for month, val in list(revenue_trend.items())[-6:]  # last 6 months
    ]
    # on a period fiscal calendar the trend is by fiscal period (#1504)
    trend_unit = (
        "periods" if dashboard.get("revenue_trend_unit") == "period" else "months"
    )

    period = dashboard.get("period", {}) or {}
    period_label = (
        f"{period.get('name', 'month').replace('_', ' ').upper()} "
        f"({period.get('start', '?')} → {period.get('end', '?')})"
        if period
        else "(unspecified window)"
    )

    company = company_name or "the business"

    lines = [
        f"Financial snapshot for {company} — {period_label}",
        "",
        "=== KEY METRICS (the ledger, as the Profit & Loss counts them) ===",
        f"Revenue:     ${total_revenue:,.0f}",
        f"Expenses:    ${total_expenses:,.0f}",
        f"Net income:  ${net_income:,.0f}",
        margin_line,
        (
            f"DSO:         {float(dso):.1f} days"
            if dso is not None
            else "DSO:         n/a (no invoice or sales receipt dated in the last 30 days is paid in full)"
        ),
        "",
        "=== TOP REVENUE CUSTOMERS (invoices and sales receipts paid in full) ===",
    ]
    lines += [f"  {name}: ${float(amt or 0):,.0f}" for name, amt in top_customers] or [
        "  (none)"
    ]

    lines += ["", "=== TOP EXPENSE CATEGORIES (the ledger, by account) ==="]
    lines += [f"  {cat}: ${float(amt or 0):,.0f}" for cat, amt in top_expenses] or [
        "  (none)"
    ]

    lines += ["", f"=== RECENT REVENUE TREND (last 6 {trend_unit}) ==="]
    lines += trend_lines or ["  (no data)"]

    lines += ["", "=== ACCOUNTS RECEIVABLE (worst outstanding balances) ==="]
    lines += [f"  {name}: ${amt:,.0f} open" for name, amt in worst_ar] or [
        "  (nothing outstanding)"
    ]

    lines += ["", "=== ACCOUNTS PAYABLE (worst outstanding balances) ==="]
    lines += [f"  {name}: ${amt:,.0f} open" for name, amt in worst_ap] or [
        "  (nothing outstanding)"
    ]

    if forecast_summary:
        lines += ["", "=== CASH FORECAST ===", f"  {forecast_summary}"]

    lines += [
        "",
        "Revenue by customer is a paid basis and can total less than Revenue; "
        "the difference is unpaid or uninvoiced income, not a loss.",
        "Produce the analyst brief now. Use only the numbers above.",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Provider adapters — each returns a dict with method/url/headers/json
# ---------------------------------------------------------------------------


def _openai_style_request(
    url: str,
    api_key: str,
    model: str,
    system: str,
    user: str,
    *,
    openai_native: bool = False,
) -> Dict[str, Any]:
    """Build an OpenAI-compatible chat-completions request.

    Shared by OpenAI, Grok, Groq, and Cloudflare (all OpenAI-compat endpoints).
    """
    reasoning = openai_native and _is_openai_reasoning_model(model)
    # Another host's model may think first under any name (_thinks_first):
    # it gets the thinking ceiling, and its request is otherwise unchanged.
    roomy = reasoning or not openai_native
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "max_completion_tokens" if openai_native else "max_tokens": (
            REASONING_MAX_TOKENS if roomy else MAX_TOKENS
        ),
    }
    # Reasoning models can reject temperature; omitting it uses the model's
    # default and keeps the request valid if its reasoning effort changes.
    if not reasoning:
        body["temperature"] = TEMPERATURE

    return {
        "method": "POST",
        "url": url,
        "headers": {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        "json": body,
    }


# ---------------------------------------------------------------------------
# Outbound URL allowlist (defense-in-depth + CodeQL trust boundary)
# ---------------------------------------------------------------------------

# Per-provider hardcoded URL prefixes. The cloudflare_worker provider is the
# only one whose URL is user-supplied; that one runs through
# validate_worker_url() and is re-validated here at call time.
_PROVIDER_URL_PREFIXES = {
    "grok": "https://api.x.ai/",
    "groq": "https://api.groq.com/",
    "openai": "https://api.openai.com/",
    "anthropic": "https://api.anthropic.com/",
    "gemini": "https://generativelanguage.googleapis.com/",
    "cloudflare": "https://api.cloudflare.com/",
    # cloudflare_worker has no static prefix — see _check_outbound_url
}


def _check_outbound_url(provider_key: str, url: str) -> str:
    """Last-line allowlist on the outbound HTTP URL.

    `build_request()` already constructs URLs from validated inputs, but
    re-validating here:
      1. Acts as defense-in-depth — a future regression in build_request
         can't accidentally let a user-controlled URL through.
      2. Gives static analyzers (CodeQL) a clear trust boundary right at
         the network sink, instead of having to trace through helpers.

    Returns the URL unchanged on success; raises AIProviderError otherwise.
    """
    if not isinstance(url, str) or not url:
        raise AIProviderError(f"{provider_key}: empty outbound URL")

    if provider_key in ("cloudflare_worker", "custom"):
        # Return the value validate_worker_url() produces (it returns the
        # normalized URL on success, raises on failure). Using the return
        # value rather than the input also gives static analyzers a clear
        # validated-string source they can trace.
        return validate_worker_url(url)

    prefix = _PROVIDER_URL_PREFIXES.get(provider_key)
    if not prefix:
        raise AIProviderError(f"{provider_key}: unknown provider")
    if not url.startswith(prefix):
        raise AIProviderError(f"{provider_key}: outbound URL not on allowlist")
    # Return the matched-prefix URL via concatenation so static analyzers
    # see the value as derived from a hardcoded constant + the suffix.
    return prefix + url[len(prefix) :]


def build_request(
    provider_key: str,
    api_key: str,
    model: str,
    system: str,
    user: str,
    account_id: Optional[str] = None,
    worker_url: Optional[str] = None,
    endpoint_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Build an httpx-ready request dict for the given provider.

    Separated from the network call so unit tests can verify the exact
    URL / headers / body without mocking httpx.
    """
    if provider_key not in PROVIDERS:
        raise ValueError(f"Unknown AI provider: {provider_key}")
    if not model:
        raise ValueError(f"{provider_key}: no model given")

    if provider_key == "grok":
        return _openai_style_request(
            "https://api.x.ai/v1/chat/completions",
            api_key,
            model,
            system,
            user,
        )

    if provider_key == "groq":
        return _openai_style_request(
            "https://api.groq.com/openai/v1/chat/completions",
            api_key,
            model,
            system,
            user,
        )

    if provider_key == "openai":
        return _openai_style_request(
            "https://api.openai.com/v1/chat/completions",
            api_key,
            model,
            system,
            user,
            openai_native=True,
        )

    if provider_key == "cloudflare":
        if not account_id:
            raise ValueError("Cloudflare Workers AI requires an account_id")
        if not CLOUDFLARE_ACCOUNT_ID_RE.fullmatch(account_id):
            raise ValueError(
                "cloudflare_account_id must be exactly 32 lowercase hex characters"
            )
        url = (
            f"https://api.cloudflare.com/client/v4/accounts/"
            f"{account_id}/ai/v1/chat/completions"
        )
        return _openai_style_request(url, api_key, model, system, user)

    if provider_key == "cloudflare_worker":
        # Self-hosted CF Worker (see cloudflare/worker.js). The user runs
        # their own Worker in their own Cloudflare account; SlowBooks only
        # holds the shared Bearer secret. URL is validated aggressively by
        # validate_worker_url() to prevent MITM / SSRF / scheme confusion.
        if not worker_url:
            raise ValueError(
                "Cloudflare Worker gateway requires worker_url — deploy "
                "cloudflare/worker.js and paste its URL in AI settings"
            )
        safe_url = validate_worker_url(worker_url)
        return _openai_style_request(safe_url, api_key, model, system, user)

    if provider_key == "custom":
        # Generic OpenAI-compatible endpoint. The base URL is user-supplied
        # and validated aggressively (https only, no private/loopback IPs,
        # no embedded credentials — see validate_worker_url). We append
        # /chat/completions to the normalized base so the user can paste
        # either the bare origin or a /v1-style base.
        if not endpoint_url:
            raise ValueError(
                "Custom provider requires endpoint_url — paste the OpenAI-"
                "compatible base URL in AI settings"
            )
        safe_url = validate_worker_url(endpoint_url)
        if not safe_url.rstrip("/").endswith("/chat/completions"):
            safe_url = safe_url.rstrip("/") + "/chat/completions"
        return _openai_style_request(safe_url, api_key, model, system, user)

    if provider_key == "anthropic":
        body = {
            "model": model,
            "max_tokens": (
                REASONING_MAX_TOKENS if _claude_thinks_by_default(model) else MAX_TOKENS
            ),
            "messages": [{"role": "user", "content": user}],
        }
        # No temperature. Anthropic's migration guide: on Claude Sonnet 5.5
        # "a non-default value returns a 400 error. Remove them." Sonnet 5.5
        # is SlowBooks' default Claude model, so every request on it, the
        # Test button's included, would be refused. The default suits the
        # models that would still take one. No thinking settings either:
        # what each model accepts differs (Sonnet 5.5 refuses "disabled",
        # Sonnet 5 takes it), and left out, each runs as it does by default.
        if system:
            body["system"] = system
        return {
            "method": "POST",
            "url": "https://api.anthropic.com/v1/messages",
            "headers": {
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            "json": body,
        }

    if provider_key == "gemini":
        # Gemini takes the API key as a URL query param (!) and has its own
        # request/response shape with role: "user" and parts: [{text: ...}].
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={api_key}"
        )
        return {
            "method": "POST",
            "url": url,
            "headers": {"Content-Type": "application/json"},
            "json": {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [
                    {"role": "user", "parts": [{"text": user}]},
                ],
                "generationConfig": {
                    "temperature": TEMPERATURE,
                    # Gemini's thinking models count their thoughts here
                    "maxOutputTokens": REASONING_MAX_TOKENS,
                },
            },
        }

    raise ValueError(f"Unhandled AI provider: {provider_key}")


# ---------------------------------------------------------------------------
# Response parsing
# ---------------------------------------------------------------------------


def parse_response(provider_key: str, body: Dict[str, Any]) -> str:
    """Extract the assistant's text from a provider response body.

    Each API puts the text in a different spot; we normalise here.
    Returns an empty string on parse failure — the caller decides
    whether to treat that as an error.
    """
    if provider_key in (
        "grok",
        "groq",
        "openai",
        "cloudflare",
        "cloudflare_worker",
        "custom",
    ):
        try:
            return body["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            return ""

    if provider_key == "anthropic":
        try:
            # content is a list of blocks: a Claude 5 model's reply begins
            # with its thinking, and the answer is every text block after it
            blocks = body.get("content") or []
            return "".join(
                block.get("text") or ""
                for block in blocks
                if isinstance(block, dict) and block.get("type") == "text"
            )
        except (KeyError, TypeError, AttributeError):
            return ""

    if provider_key == "gemini":
        try:
            parts = body["candidates"][0]["content"]["parts"]
            # Gemini parts are a list; concatenate any text fields.
            return "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        except (KeyError, IndexError, TypeError):
            return ""

    return ""


# ---------------------------------------------------------------------------
# Network call
# ---------------------------------------------------------------------------


class AIProviderError(Exception):
    """Raised when the AI provider returns a non-2xx or malformed response."""


def _hardened_client(timeout: float) -> httpx.Client:
    """Build an httpx.Client with explicit security defaults.

    Every outbound AI call goes through one of these so the security
    posture is obvious from the code (not implicit httpx defaults):

      * ``verify=True``        — TLS cert validation on; no downgrade
      * ``follow_redirects=False`` — a compromised upstream can't 302 us
        into a different host/scheme (e.g. cleartext or an SSRF target)
      * explicit timeout       — no hang forever on a dead provider
      * minimal User-Agent     — don't leak version strings
    """
    return httpx.Client(
        timeout=timeout,
        verify=True,
        follow_redirects=False,
        headers={"User-Agent": "slowbooks-pro-ai/1.0"},
    )


def call_provider(
    provider_key: str,
    api_key: str,
    model: str,
    system: str,
    user: str,
    account_id: Optional[str] = None,
    worker_url: Optional[str] = None,
    endpoint_url: Optional[str] = None,
    timeout: Optional[float] = None,
    client: Optional[httpx.Client] = None,
) -> str:
    """Make the HTTP call and return the assistant's text.

    `client` is injectable for tests that want to stub out the transport.
    `timeout` defaults to the model's: longer for one that thinks first.
    """
    if timeout is None:
        timeout = _timeout_for(provider_key, model)
    req = build_request(
        provider_key,
        api_key,
        model,
        system,
        user,
        account_id,
        worker_url,
        endpoint_url,
    )
    # Re-validate outbound URL against the per-provider allowlist before
    # any network IO. Defense-in-depth + CodeQL trust boundary at the sink.
    safe_url = _check_outbound_url(provider_key, req["url"])

    try:
        if client is None:
            with _hardened_client(timeout) as c:
                resp = c.request(
                    req["method"], safe_url, headers=req["headers"], json=req["json"]
                )
        else:
            resp = client.request(
                req["method"], safe_url, headers=req["headers"], json=req["json"]
            )
    except httpx.HTTPError as e:
        # Never include api_key in the exception — it might have been
        # substituted into the URL (Gemini).
        raise AIProviderError(f"{provider_key}: network error") from e

    if resp.status_code >= 400:
        # Surface the provider's error message (minus any echoed keys)
        # to the caller so the UI can show something useful.
        text = resp.text
        if api_key and api_key in text:
            text = text.replace(api_key, "***REDACTED***")
        raise AIProviderError(f"{provider_key}: HTTP {resp.status_code} — {text[:500]}")

    try:
        body = resp.json()
    except ValueError as e:
        raise AIProviderError(f"{provider_key}: non-JSON response") from e

    text = parse_response(provider_key, body)
    if not text:
        _explain_no_answer(provider_key, body)
    if not text:
        raise AIProviderError(f"{provider_key}: empty response (body shape unexpected)")
    return text


def generate_insights(
    provider_key: str,
    api_key: str,
    model: str,
    dashboard: Dict[str, Any],
    company_name: str = "",
    account_id: Optional[str] = None,
    worker_url: Optional[str] = None,
    endpoint_url: Optional[str] = None,
    client: Optional[httpx.Client] = None,
) -> Dict[str, Any]:
    """End-to-end: build prompt, call provider, return structured result."""
    prompt = build_insights_prompt(dashboard, company_name)
    text = call_provider(
        provider_key=provider_key,
        api_key=api_key,
        model=model,
        system=SYSTEM_PROMPT,
        user=prompt,
        account_id=account_id,
        worker_url=worker_url,
        endpoint_url=endpoint_url,
        client=client,
    )
    return {
        "insights": text,
        "provider": provider_key,
        "provider_label": PROVIDERS[provider_key].label,
        "model": model,
        "generated_at": date.today().isoformat(),
    }


# ---------------------------------------------------------------------------
# The provider's own model list (#254)
# ---------------------------------------------------------------------------

# Families on an OpenAI-shaped list that don't do chat: embeddings, speech,
# images, moderation, the old completion models. The list endpoints of
# OpenAI, Groq and OpenAI-compatible gateways return every model with no
# field that says what it does, so these are left out by name. xAI,
# Anthropic, Gemini and Cloudflare each say which models generate text, and
# are filtered by that instead.
_NOT_CHAT = re.compile(
    r"embed|tts|whisper|transcri|audio|speech|realtime|image|dall-e|sora|"
    r"moderation|guard|davinci|babbage|curie|ada-|computer-use|search-",
    re.I,
)


def build_models_request(
    provider_key: str,
    api_key: str,
    account_id: Optional[str] = None,
    worker_url: Optional[str] = None,
    endpoint_url: Optional[str] = None,
) -> Dict[str, Any]:
    """The GET that lists the provider's models, in the same shape as
    build_request. Each provider's own endpoint; the key goes in a header,
    never in the URL (Gemini's chat request carries it in the URL; its
    list takes `x-goog-api-key`)."""
    if provider_key not in PROVIDERS:
        raise ValueError(f"Unknown AI provider: {provider_key}")
    bearer = {"Authorization": f"Bearer {api_key}"}
    if provider_key == "anthropic":
        return {
            "method": "GET",
            "url": "https://api.anthropic.com/v1/models?limit=1000",
            "headers": {"x-api-key": api_key, "anthropic-version": "2023-06-01"},
        }
    if provider_key == "grok":
        # xAI's own list of its language models (/v1/models has the image
        # models in it too)
        return {
            "method": "GET",
            "url": "https://api.x.ai/v1/language-models",
            "headers": bearer,
        }
    if provider_key == "groq":
        return {
            "method": "GET",
            "url": "https://api.groq.com/openai/v1/models",
            "headers": bearer,
        }
    if provider_key == "openai":
        return {
            "method": "GET",
            "url": "https://api.openai.com/v1/models",
            "headers": bearer,
        }
    if provider_key == "gemini":
        return {
            "method": "GET",
            "url": "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000",
            "headers": {"x-goog-api-key": api_key},
        }
    if provider_key == "cloudflare":
        if not account_id or not CLOUDFLARE_ACCOUNT_ID_RE.fullmatch(account_id):
            raise ValueError("cloudflare: a valid account id is required")
        return {
            "method": "GET",
            "url": (
                f"https://api.cloudflare.com/client/v4/accounts/{account_id}"
                "/ai/models/search?per_page=100&task=Text%20Generation"
            ),
            "headers": bearer,
        }
    if provider_key in ("cloudflare_worker", "custom"):
        # An OpenAI-compatible endpoint usually has /models beside
        # /chat/completions; a gateway without it answers with an error,
        # and the page keeps the typed model ID.
        base = worker_url if provider_key == "cloudflare_worker" else endpoint_url
        if not base:
            raise ValueError(f"{provider_key}: no endpoint URL")
        safe = validate_worker_url(base).rstrip("/")
        if safe.endswith("/chat/completions"):
            safe = safe[: -len("/chat/completions")]
        return {"method": "GET", "url": safe + "/models", "headers": bearer}
    raise ValueError(f"Unknown AI provider: {provider_key}")


def _created(m: Dict[str, Any]) -> float:
    try:
        return float(m.get("created") or 0)
    except (TypeError, ValueError):
        return 0.0


def parse_models(provider_key: str, body: Any) -> list:
    """The models a company can choose from, as [{id, label}], from the
    provider's list response: the text-generating ones, newest first where
    the provider says when each was released."""
    if not isinstance(body, dict):
        return []
    out: list = []
    if provider_key == "anthropic":
        for m in body.get("data") or []:
            if not isinstance(m, dict) or not m.get("id"):
                continue
            # a deprecated model is closed to new adopters; a company
            # already on one keeps it, shown as Custom
            if m.get("lifecycle", "active") != "active":
                continue
            out.append({"id": m["id"], "label": m.get("display_name") or m["id"]})
        return out
    if provider_key == "grok":
        for m in body.get("models") or []:
            if not isinstance(m, dict) or not m.get("id"):
                continue
            outputs = m.get("output_modalities")
            if isinstance(outputs, list) and "text" not in outputs:
                continue
            out.append({"id": m["id"], "label": m["id"]})
        return out
    if provider_key == "gemini":
        for m in body.get("models") or []:
            if not isinstance(m, dict) or not m.get("name"):
                continue
            if "generateContent" not in (m.get("supportedGenerationMethods") or []):
                continue
            mid = str(m["name"]).removeprefix("models/")
            out.append({"id": mid, "label": m.get("displayName") or mid})
        return out
    if provider_key == "cloudflare":
        for m in body.get("result") or []:
            if not isinstance(m, dict) or not m.get("name"):
                continue
            task = m.get("task") or {}
            if isinstance(task, dict) and task.get("name") not in (
                None,
                "Text Generation",
            ):
                continue
            out.append({"id": m["name"], "label": m["name"]})
        return out
    # OpenAI, Groq, and OpenAI-compatible gateways
    rows = [
        m
        for m in (body.get("data") or [])
        if isinstance(m, dict)
        and m.get("id")
        and not _NOT_CHAT.search(str(m["id"]))
        and m.get("active", True) is not False
    ]
    rows.sort(key=_created, reverse=True)
    return [{"id": m["id"], "label": m["id"]} for m in rows]


def list_models(
    provider_key: str,
    api_key: str,
    account_id: Optional[str] = None,
    worker_url: Optional[str] = None,
    endpoint_url: Optional[str] = None,
    client: Optional[httpx.Client] = None,
) -> list:
    """Ask the provider which models it offers. The same hardened client and
    outbound allowlist as every other call; the key is never in a URL or an
    error message."""
    try:
        req = build_models_request(
            provider_key, api_key, account_id, worker_url, endpoint_url
        )
    except ValueError as e:
        raise AIProviderError(f"{provider_key}: {e}") from e
    safe_url = _check_outbound_url(provider_key, req["url"])
    try:
        if client is None:
            with _hardened_client(DEFAULT_TIMEOUT) as c:
                resp = c.request(req["method"], safe_url, headers=req["headers"])
        else:
            resp = client.request(req["method"], safe_url, headers=req["headers"])
    except httpx.HTTPError as e:
        raise AIProviderError(f"{provider_key}: network error") from e
    if resp.status_code >= 400:
        text = resp.text
        if api_key and api_key in text:
            text = text.replace(api_key, "***REDACTED***")
        raise AIProviderError(f"{provider_key}: HTTP {resp.status_code} — {text[:300]}")
    try:
        body = resp.json()
    except ValueError as e:
        raise AIProviderError(f"{provider_key}: the model list was not JSON") from e
    models = parse_models(provider_key, body)
    if not models:
        raise AIProviderError(
            f"{provider_key}: the provider listed no text models for this key"
        )
    return models


# ---------------------------------------------------------------------------
# Tool-calling / function-calling loop (Phase 9.5b)
# Supports OpenAI, Anthropic, and Gemini wire formats with max 8 iterations
# ---------------------------------------------------------------------------


def call_with_tools(
    provider_key: str,
    api_key: str,
    model: str,
    user_question: str,
    tools: Dict[str, Any],
    tool_executor,
    account_id: Optional[str] = None,
    worker_url: Optional[str] = None,
    endpoint_url: Optional[str] = None,
    max_calls: int = 8,
    client: Optional[httpx.Client] = None,
) -> Dict[str, Any]:
    """
    Execute a tool-calling loop against an LLM that supports function calling.

    Takes a user question, gets the LLM to call tools, executes them, feeds
    results back to the LLM, repeats until the LLM responds with text (no
    more tool calls) or max_calls is hit.

    Args:
        provider_key: "grok" | "groq" | "openai" | "cloudflare" | "anthropic" | "gemini"
        api_key: Provider's API key
        model: Model identifier
        user_question: The user's query
        tools: Dict of {tool_name: {name, description, parameters, ...}}
        tool_executor: Callable(tool_name, **kwargs) -> dict result
        account_id: For Cloudflare (optional)
        max_calls: Max tool call iterations (default 8)
        client: httpx.Client for testing (optional)

    Returns:
        {
            "provider": str,
            "model": str,
            "final_response": str,
            "tool_calls": [{tool_name, params, result}, ...],
            "call_count": int,
            "success": bool,
        }
    """
    spec = PROVIDERS.get(provider_key)
    if not spec:
        raise ValueError(f"Unknown provider: {provider_key}")

    wire_format = spec.wire_format
    messages = [{"role": "user", "content": user_question}]
    gemini_contents = [{"role": "user", "parts": [{"text": user_question}]}]
    tool_calls_made = []
    iteration = 0

    while iteration < max_calls:
        iteration += 1

        # Build the request with tools included
        if wire_format == "openai":
            # OpenAI format: include tools in the request
            req = build_request(
                provider_key,
                api_key,
                model,
                "",
                user_question,
                account_id,
                worker_url,
                endpoint_url,
            )
            req["json"]["messages"] = messages
            req["json"]["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool["name"],
                        "description": tool.get("description", ""),
                        "parameters": tool.get("parameters", {}),
                    },
                }
                for tool in tools.values()
            ]

        elif wire_format == "anthropic":
            # Anthropic format: tools at top level
            req = build_request(
                provider_key,
                api_key,
                model,
                "",
                user_question,
                account_id,
                worker_url,
                endpoint_url,
            )
            req["json"]["messages"] = messages
            req["json"]["tools"] = [
                {
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "input_schema": {
                        "type": "object",
                        "properties": tool.get("parameters", {}).get("properties", {}),
                        "required": tool.get("parameters", {}).get("required", []),
                    },
                }
                for tool in tools.values()
            ]

        elif wire_format == "gemini":
            # Gemini has a different tool format
            req = build_request(
                provider_key,
                api_key,
                model,
                "",
                user_question,
                account_id,
                worker_url,
                endpoint_url,
            )
            req["json"]["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": tool["name"],
                            "description": tool.get("description", ""),
                            "parameters": {
                                "type": "object",
                                "properties": tool.get("parameters", {}).get(
                                    "properties", {}
                                ),
                            },
                        }
                        for tool in tools.values()
                    ]
                }
            ]
            req["json"]["contents"] = gemini_contents
            if "messages" in req["json"]:
                del req["json"]["messages"]
        else:
            raise ValueError(
                f"Tool calling not supported for wire format: {wire_format}"
            )

        # Re-validate outbound URL against the per-provider allowlist before
        # any network IO. Defense-in-depth + CodeQL trust boundary at the sink.
        safe_url = _check_outbound_url(provider_key, req["url"])

        # Make the call — reuses the same hardened-client profile as
        # call_provider (verify=True, follow_redirects=False, explicit UA).
        try:
            if client is None:
                with _hardened_client(_timeout_for(provider_key, model)) as c:
                    resp = c.request(
                        req["method"],
                        safe_url,
                        headers=req["headers"],
                        json=req["json"],
                    )
            else:
                resp = client.request(
                    req["method"], safe_url, headers=req["headers"], json=req["json"]
                )
        except httpx.HTTPError as e:
            raise AIProviderError(f"{provider_key}: network error") from e

        if resp.status_code >= 400:
            text = resp.text
            if api_key and api_key in text:
                text = text.replace(api_key, "***REDACTED***")
            raise AIProviderError(
                f"{provider_key}: HTTP {resp.status_code} — {text[:500]}"
            )

        try:
            body = resp.json()
        except ValueError as e:
            raise AIProviderError(f"{provider_key}: non-JSON response") from e

        # Parse response and check for tool calls
        tool_calls = _extract_tool_calls(wire_format, body)

        if not tool_calls:
            # No tool calls — LLM is done. Extract final text.
            final_text = parse_response(provider_key, body)
            if not final_text:
                _explain_no_answer(provider_key, body)
            return {
                "provider": provider_key,
                "model": model,
                "final_response": final_text,
                "tool_calls": tool_calls_made,
                "call_count": iteration,
                "success": bool(final_text),
            }

        # Execute the tool calls and build results
        anthropic_results = []
        for call in tool_calls:
            tool_name = call.get("name")
            tool_params = call.get("arguments", {})
            result = tool_executor(tool_name, **tool_params)
            tool_calls_made.append(
                {
                    "tool_name": tool_name,
                    "params": tool_params,
                    "result": result,
                }
            )

            # Add the assistant's response (tool call request) to messages
            if wire_format == "openai":
                messages.append(
                    {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": f"call_{len(tool_calls_made)}",
                                "type": "function",
                                "function": {
                                    "name": tool_name,
                                    "arguments": str(tool_params),
                                },
                            }
                        ],
                    }
                )
                # Add tool result
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": f"call_{len(tool_calls_made)}",
                        "content": str(result),
                    }
                )

            elif wire_format == "anthropic":
                anthropic_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": call.get("id"),
                        "content": json.dumps(result, default=str),
                    }
                )

            elif wire_format == "gemini":
                gemini_contents.append(
                    {
                        "role": "model",
                        "parts": [
                            {
                                "functionCall": {
                                    "name": tool_name,
                                    "args": tool_params,
                                }
                            }
                        ],
                    }
                )
                gemini_contents.append(
                    {
                        "role": "function",
                        "parts": [
                            {
                                "functionResponse": {
                                    "name": tool_name,
                                    "response": {"content": str(result)},
                                }
                            }
                        ],
                    }
                )

        if wire_format == "anthropic":
            # Claude's turn goes back exactly as it came, every block in it:
            # a Claude 5 model's thinking blocks must be passed back
            # unchanged in a tool loop, and each tool_use is answered by the
            # id Claude gave it, all in one user turn (a turn was rebuilt
            # per call before, under made-up ids, without the thinking).
            messages.append({"role": "assistant", "content": body.get("content") or []})
            messages.append({"role": "user", "content": anthropic_results})

    # Max iterations reached
    return {
        "provider": provider_key,
        "model": model,
        "final_response": "Max tool calls reached without final response",
        "tool_calls": tool_calls_made,
        "call_count": iteration,
        "success": False,
    }


def _extract_tool_calls(wire_format: str, body: Dict[str, Any]) -> list:
    """Extract tool calls from the provider's response body.

    Returns list of {name, arguments} dicts, or [] if no tool calls.
    """
    if wire_format in ("grok", "groq", "openai", "cloudflare"):
        # OpenAI format: choices[0].message.tool_calls
        try:
            choice = body.get("choices", [{}])[0]
            message = choice.get("message", {})
            return [
                {
                    "name": tc.get("function", {}).get("name"),
                    "arguments": _parse_json_args(
                        tc.get("function", {}).get("arguments", "{}")
                    ),
                }
                for tc in message.get("tool_calls", [])
            ]
        except (KeyError, IndexError, TypeError):
            return []

    elif wire_format == "anthropic":
        # Anthropic format: content array with type: tool_use blocks
        try:
            content = body.get("content", [])
            return [
                {
                    "id": c.get("id"),
                    "name": c.get("name"),
                    "arguments": c.get("input", {}),
                }
                for c in content
                if isinstance(c, dict) and c.get("type") == "tool_use"
            ]
        except (KeyError, TypeError):
            return []

    elif wire_format == "gemini":
        # Gemini format: candidates[0].content.parts with functionCall
        try:
            candidate = body.get("candidates", [{}])[0]
            content = candidate.get("content", {})
            parts = content.get("parts", [])
            return [
                {
                    "name": p.get("functionCall", {}).get("name"),
                    "arguments": p.get("functionCall", {}).get("args", {}),
                }
                for p in parts
                if isinstance(p, dict) and "functionCall" in p
            ]
        except (KeyError, IndexError, TypeError):
            return []

    return []


def _parse_json_args(args_str: str) -> Dict[str, Any]:
    """Parse JSON arguments string (from OpenAI format)."""
    if isinstance(args_str, dict):
        return args_str
    try:
        import json

        return json.loads(args_str)
    except (ValueError, TypeError):
        return {}
