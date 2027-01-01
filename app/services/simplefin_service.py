# ============================================================================
# SimpleFIN bank feeds — pull account balances + transactions from a
# SimpleFIN server the *user* signs up for: the reference Bridge
# (bridge.simplefin.org) or any other provider that issues setup tokens.
# Nothing here is tied to one host; the claim URL inside the token decides.
#
# Protocol (https://www.simplefin.org/protocol.html):
#   1. User pastes a one-time SETUP TOKEN (base64 of a claim URL).
#   2. We POST the claim URL once and receive a permanent ACCESS URL with
#      embedded basic-auth credentials — stored as a secret setting.
#   3. Sync = GET {access_url}/accounts?start-date=... — plain JSON, no
#      OAuth, no webhooks. Desktop-friendly: outbound HTTPS only.
#
# Transactions are funneled through the same dedup + bank-rules path as
# OFX (import_transactions), keyed on SimpleFIN's stable transaction id.
# Request builders are pure functions returning httpx-ready dicts so unit
# tests can assert the exact URL/params without touching the network
# (same pattern as app/services/payments and ai_service).
# ============================================================================

import base64
import binascii
import ipaddress
import json
import logging
import socket
import ssl
import time as _time
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qsl, urljoin, urlsplit, urlunsplit

import httpx
from sqlalchemy.orm import Session

from app.services.feed_names import last_four_only
from app.services.ofx_import import import_transactions

logger = logging.getLogger(__name__)

# How long one request to the bridge may take (#1002). A bridge that refreshes
# several institutions on one request takes 20–45 s on a slow night, so 30 s
# timed out syncs through no fault of the user's side; the default is 120 s,
# and SLOWBOOKS_SIMPLEFIN_TIMEOUT in the .env raises or lowers it (a number of
# seconds, floor 10).
DEFAULT_TIMEOUT = 120.0
TIMEOUT_SETTING = "SLOWBOOKS_SIMPLEFIN_TIMEOUT"

# Which accounts a sync may see, and from what day: per company, in its own
# settings, since a SimpleFIN connection belongs to one company. One SimpleFIN
# login often reaches personal accounts beside the business ones, and every
# request asked the bridge for every account, keeping each one's name and
# balance in the accounts cache. simplefin_only_accounts names the SimpleFIN
# account ids the company syncs (a JSON list; "" = every account): every
# request asks for only those (the protocol's account= parameter) and every
# answer is cut down to them. simplefin_not_before (YYYY-MM-DD; "" = none) is
# the earliest day a sync brings in, for a company moving its books from
# another program whose last weeks are already entered: a floor no request
# goes below, read the way every start-date is sent, 00:00 UTC of that day.
ONLY_ACCOUNTS_KEY = "simplefin_only_accounts"
NOT_BEFORE_KEY = "simplefin_not_before"
MAX_ACCOUNT_ID = 200


def request_timeout() -> float:
    """The bridge timeout in seconds: the .env setting when it is a number, else the default."""
    import os

    raw = (os.environ.get(TIMEOUT_SETTING) or "").strip()
    try:
        return max(10.0, float(raw)) if raw else DEFAULT_TIMEOUT
    except ValueError:
        return DEFAULT_TIMEOUT


# First sync reaches back this far; later syncs re-request a small overlap
# window before the last sync (dedup makes the overlap harmless). The
# reference bridge caps requests at 90 days and returns a warning when
# exceeded — 85 stays cleanly inside regardless of timezone arithmetic.
FIRST_SYNC_DAYS = 85
RESYNC_OVERLAP_DAYS = 7

# Older history, on request: a SimpleFIN server keeps as much as its bank
# connection gives it (the reference Bridge about 90 days, BankSync up to a
# year). A request may not span more than the Bridge's 90 days, so a longer
# reach is asked for in slices of this many days, oldest first.
HISTORY_WINDOW_DAYS = 85
MAX_HISTORY_MONTHS = 24


class SimpleFINError(Exception):
    """Raised with a user-safe message — never wraps raw exception text."""


# Redirects (#1975). SimpleFIN's developer guide tells clients to follow
# redirects, and its bridge answers HTTP 307 with a Location of the same URL
# while it is not ready. httpx never follows one here (see send()): each is
# followed by hand, through the same checks as the first request, and only
# to the origin the request was made to, so the credentials go nowhere else.
MAX_REDIRECTS = 3
# the wait before asking the same URL again, per try, when the answer carries
# no usable Retry-After; a Retry-After is honored up to the cap
REDIRECT_BACKOFF = (1.0, 2.0, 4.0)
RETRY_AFTER_CAP = 10.0
# statuses that keep the method and body; the others are followed for a GET only
_REDIRECT_SAME_METHOD = (307, 308)
_REDIRECT_GET_ONLY = (301, 302, 303)

# module names so a test can stand in a clock that does not really wait
_sleep = _time.sleep
_monotonic = _time.monotonic

DNS_SENTENCE = (
    "Could not find the SimpleFIN bridge by its name (the DNS lookup failed). "
    "Check the internet connection on this computer, then try again."
)
CERTIFICATE_SENTENCE = (
    "The SimpleFIN bridge's security certificate could not be verified, so "
    "nothing was sent. Check this computer's date and time, and whether a "
    "network filter or antivirus is inspecting secure connections."
)
TLS_SENTENCE = (
    "A secure connection to the SimpleFIN bridge could not be set up, so "
    "nothing was sent. Try again; if it keeps happening, check for a network "
    "filter between this computer and the bridge."
)
UNREACHABLE_SENTENCE = "Could not reach the SimpleFIN bridge right now"
PAYMENT_SENTENCE = (
    'SimpleFIN answered "payment required" (HTTP 402). This does not always '
    "mean money is owed: check your SimpleFIN account, or ask SimpleFIN, then "
    "try again."
)
OTHER_ORIGIN_SENTENCE = (
    "SimpleFIN redirected the request to a different address. SlowBooks Pro "
    "did not follow it, and your SimpleFIN credentials were not sent there."
)
INSECURE_REDIRECT_SENTENCE = (
    "SimpleFIN redirected the request to an address that is not https. "
    "SlowBooks Pro did not follow it."
)


def not_ready_sentence(tries: int, elapsed: float) -> str:
    return (
        "SimpleFIN was not ready: it asked SlowBooks Pro to try again "
        f"{tries} times over {elapsed:.0f} seconds. Wait a few minutes, then "
        "try again."
    )


def status_sentence(status: int) -> str:
    """What an HTTP answer that is neither the data nor a refusal says: the
    number, so one failure can be told from another (#1975)."""
    if status == 402:
        return PAYMENT_SENTENCE
    if status >= 500:
        return (
            "The SimpleFIN bridge is unavailable right now (it answered HTTP "
            f"{status}). Try again later."
        )
    return (
        f"SimpleFIN gave an answer SlowBooks Pro did not expect (HTTP {status}). "
        "Try again later; if it keeps happening, ask your SimpleFIN provider."
    )


def _assert_public_https(url: str) -> str:
    """SSRF guard: bridge URLs are user-supplied by design (self-hosted
    bridges are a feature), so before any request we require https and
    refuse hosts that resolve to non-public addresses — loopback, RFC1918,
    link-local/metadata, and friends. A hostile setup token must not be
    able to point SlowBooks at localhost services or the LAN.

    Returns the address that passed, so the caller connects to THAT address
    and not to whatever a second lookup returns (DNS rebinding)."""
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise SimpleFINError("Bridge URLs must use https")
    host = parts.hostname or ""
    if not host:
        raise SimpleFINError("Bridge URL has no hostname")
    try:
        infos = socket.getaddrinfo(host, parts.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        # the class only: the hostname stays out of the log
        logger.warning("SimpleFIN bridge name lookup failed: %s", type(exc).__name__)
        raise SimpleFINError(DNS_SENTENCE)
    if not infos:
        logger.warning("SimpleFIN bridge name lookup returned no address")
        raise SimpleFINError(DNS_SENTENCE)
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise SimpleFINError(
                "Bridge host resolves to a private or local address — refusing"
            )
    return infos[0][4][0]


def _pin(url: str, address: str) -> tuple[str, dict]:
    """Rewrite `url` to connect to `address` while keeping the hostname for
    the Host header and TLS (SNI + certificate check), so the socket cannot
    be steered elsewhere by a second DNS answer."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    ip = ipaddress.ip_address(address)
    netloc = f"[{address}]" if ip.version == 6 else address
    if parts.port:
        netloc += f":{parts.port}"
    pinned = urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    return pinned, {"host": host, "sni": host}


def timeout_sentence(exc: Exception, elapsed: float, timeout: float) -> str:
    """What a timed-out request says (#1002, #1017). A read that took the
    whole configured wait is a slow bridge, and raising the setting helps; a
    connect that was never answered (Windows gives up after its SYN retries,
    about 21 s, long before the setting) is a bridge that can't be reached,
    and the sentence says what was measured, not a wait that never happened."""
    # a read timeout fires only once the configured wait has run; a connect
    # timeout is the network giving up, whenever that was
    if isinstance(exc, httpx.ConnectTimeout):
        return (
            "Could not reach the SimpleFIN bridge: the connection was not "
            f"answered after {elapsed:.0f} seconds. Check the bridge address "
            "and your network, then try again."
        )
    return (
        f"SimpleFIN did not answer within {timeout:g} seconds. A bridge that "
        "refreshes several banks can be slow; try again, or raise "
        f"{TIMEOUT_SETTING} in the .env to wait longer."
    )


def parse_only_accounts(raw: str | None) -> list[str] | None:
    """The company's stored account list, or None for every account. A
    stored value that is not a list of ids, or names none, refuses rather
    than reading as every account, so a damaged setting never opens the feed
    to an account the company left out."""
    text = (raw or "").strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    try:
        ids = clean_account_ids(data) if isinstance(data, list) else None
    except SimpleFINError:
        ids = None
    if not ids:
        raise SimpleFINError(
            "The accounts this company syncs could not be read. Choose them "
            "again in Settings, under Connections, Bank Feeds"
        )
    return ids


def clean_account_ids(values) -> list[str]:
    """The ids as they are stored: text, trimmed, each once, in order. An
    entry that is not an id (empty, too long, not text) is refused."""
    out: list[str] = []
    for value in values:
        if not isinstance(value, (str, int)) or isinstance(value, bool):
            raise SimpleFINError("A SimpleFIN account id is text, such as ACT-1")
        text = str(value).strip()
        if not text or len(text) > MAX_ACCOUNT_ID:
            raise SimpleFINError(
                f"A SimpleFIN account id is 1 to {MAX_ACCOUNT_ID} characters"
            )
        if text not in out:
            out.append(text)
    return out


def only_allowed(data: dict, ids: list[str] | None) -> dict:
    """The bridge's answer with every account the company does not sync
    left out, and every error the bridge tied to one of those accounts."""
    if ids is None:
        return data
    keep = set(ids)
    errors = []
    for err in data.get("errors", []) or []:
        if isinstance(err, dict) and err.get("account_id") is not None:
            if str(err["account_id"]) not in keep:
                continue
        errors.append(err)
    return {
        **data,
        "errors": errors,
        "accounts": [
            a
            for a in data.get("accounts", [])
            if isinstance(a, dict) and str(a.get("id", "")) in keep
        ],
    }


def parse_not_before(raw: str | None) -> date | None:
    """The company's stored date floor, or None when it has none. A value
    that is not a YYYY-MM-DD date refuses every sync: a damaged floor must
    never read as no floor."""
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise SimpleFINError(
            "The first day this company's bank feed imports could not be "
            "read. Set it again in Settings, under Connections, Bank Feeds"
        )


def drop_before_floor(data: dict, floor: date | None) -> dict:
    """The bridge's answer without any transaction posted before the floor,
    whatever window was asked for. A pending line (no posted time) is judged
    by its transacted_at."""
    if floor is None:
        return data
    cutoff = _epoch(floor)
    accounts = []
    for acct in data.get("accounts", []):
        txns = acct.get("transactions")
        if isinstance(txns, list):
            acct = {
                **acct,
                "transactions": [t for t in txns if _when(t) >= cutoff],
            }
        accounts.append(acct)
    return {**data, "accounts": accounts}


def _when(txn) -> int:
    """A transaction's posted time, else its transacted_at, as epoch
    seconds; 0 (kept) when it carries neither."""
    if not isinstance(txn, dict):
        return 0
    for key in ("posted", "transacted_at"):
        try:
            when = int(txn.get(key) or 0)
        except (TypeError, ValueError):
            when = 0
        if when:
            return when
    return 0


def send(request: dict, timeout: float | None = None) -> httpx.Response:
    """Execute a request dict from a build_* function (hardened defaults).

    Every outbound URL passes the SSRF guard first — this is the single
    network chokepoint for the SimpleFIN feature — and the connection is
    made to the address the guard approved (host header and SNI keep the
    hostname), then the peer address is checked once more after connect.

    A redirect is followed by hand (#1975), at most MAX_REDIRECTS times and
    only to the origin the request was made to; each hop goes through the
    same guard, pin and peer check. `timeout` is also the deadline for the
    whole exchange, waits included, so a bridge that keeps answering "not
    ready" cannot hold a sync open."""
    if timeout is None:
        timeout = request_timeout()
    method = request["method"]
    origin = _origin(request["url"])
    # the first request is sent as built; a followed one carries its whole
    # URL (the Location's own query) and no separate params
    url, params = request["url"], request.get("params")
    current = str(httpx.Request(method, url, params=params).url)
    started = _monotonic()
    follows = 0
    same_url_tries = 0
    while True:
        remaining = timeout - (_monotonic() - started)
        if follows and remaining <= 0:
            raise _gave_up(follows, same_url_tries, started)
        response = _send_once(
            method,
            url,
            params,
            request.get("auth"),
            request.get("content"),
            min(timeout, remaining) if follows else timeout,
            timeout,
            follows,
            started,
        )
        target = _redirect_target(method, current, response)
        if target is None:
            if follows:
                logger.info(
                    "SimpleFIN answered HTTP %s after %d redirect(s), %.1fs",
                    response.status_code,
                    follows,
                    _monotonic() - started,
                )
            return response
        if urlsplit(target).scheme != "https":
            logger.warning(
                "SimpleFIN redirect refused (not https): HTTP %s, hop %d, %.1fs",
                response.status_code,
                follows,
                _monotonic() - started,
            )
            raise SimpleFINError(INSECURE_REDIRECT_SENTENCE)
        if _origin(target) != origin:
            logger.warning(
                "SimpleFIN redirect refused (another origin): HTTP %s, hop %d, %.1fs",
                response.status_code,
                follows,
                _monotonic() - started,
            )
            raise SimpleFINError(OTHER_ORIGIN_SENTENCE)
        same_url = _same_url(target, current)
        if same_url:
            same_url_tries += 1
        if follows >= MAX_REDIRECTS:
            raise _gave_up(follows, same_url_tries, started, response.status_code)
        wait = _redirect_wait(response, same_url, same_url_tries)
        if wait:
            if _monotonic() - started + wait >= timeout:
                raise _gave_up(follows, same_url_tries, started, response.status_code)
            _sleep(wait)
        follows += 1
        logger.info(
            "SimpleFIN redirect followed: HTTP %s, hop %d, %.1fs",
            response.status_code,
            follows,
            _monotonic() - started,
        )
        url, params, current = target, None, target


def _send_once(
    method, url, params, auth, content, hop_timeout, timeout, hop, started
) -> httpx.Response:
    """One request, guarded and pinned; never follows a redirect itself."""
    address = _assert_public_https(url)
    pinned_url, names = _pin(url, address)
    hop_started = _monotonic()
    try:
        # follow_redirects=False is load-bearing: a redirect would resolve a
        # new hostname and step straight around the pin. Keep it off; send()
        # follows each one itself, through the guard above.
        with httpx.Client(
            verify=True,
            follow_redirects=False,
            timeout=hop_timeout,
            headers={"User-Agent": "slowbooks-bankfeed", "Host": names["host"]},
            trust_env=False,
        ) as client:
            response = client.request(
                method,
                pinned_url,
                params=params,
                auth=auth,
                content=content,
                extensions={"sni_hostname": names["sni"]},
            )
            # Peer check while the socket is still open (after the client
            # closes, getpeername() is EBADF on Linux / WSAENOTSOCK on
            # Windows — the 2.9.3 gate found exactly that). A stream that
            # cannot report its peer is not evidence either way.
            peer = _peer_address(response)
    except httpx.TimeoutException as exc:
        # class, hop and time only: an exception's text or traceback is not
        # logged, so no address or credential can ride along (#1975)
        logger.warning(
            "SimpleFIN bridge request timed out: %s, hop %d, %.1fs",
            type(exc).__name__,
            hop,
            _monotonic() - started,
        )
        raise SimpleFINError(timeout_sentence(exc, _monotonic() - hop_started, timeout))
    except httpx.RequestError as exc:
        cause = _tls_cause(exc)
        logger.warning(
            "SimpleFIN bridge request failed: %s%s, hop %d, %.1fs",
            type(exc).__name__,
            f" ({type(cause).__name__})" if cause is not None else "",
            hop,
            _monotonic() - started,
        )
        if isinstance(cause, ssl.SSLCertVerificationError):
            raise SimpleFINError(CERTIFICATE_SENTENCE)
        if cause is not None:
            raise SimpleFINError(TLS_SENTENCE)
        raise SimpleFINError(UNREACHABLE_SENTENCE)
    if peer and not ipaddress.ip_address(peer).is_global:
        raise SimpleFINError(
            "Bridge host resolves to a private or local address — refusing"
        )
    return response


def _tls_cause(exc: BaseException) -> ssl.SSLError | None:
    """The TLS error under a failed request, if there is one: httpx wraps
    it, so it is found by walking what the exception was raised from."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, ssl.SSLError):
            return exc
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return None


def _origin(url: str) -> tuple[str, str, int]:
    parts = urlsplit(url)
    return (parts.scheme, (parts.hostname or "").lower(), parts.port or 443)


def _same_url(a: str, b: str) -> bool:
    """The same origin, path and query (in any order): "ask me again"."""
    pa, pb = urlsplit(a), urlsplit(b)
    return (
        _origin(a) == _origin(b)
        and (pa.path or "/") == (pb.path or "/")
        and sorted(parse_qsl(pa.query, keep_blank_values=True))
        == sorted(parse_qsl(pb.query, keep_blank_values=True))
    )


def _redirect_target(method: str, current: str, response: httpx.Response) -> str | None:
    """Where a redirect answer points, as a whole URL, or None when the
    answer is not a redirect this request follows. A relative Location is
    read against the hostname URL the request was made to, never the pinned
    address. Any user:password@ in it is dropped, and so is a fragment."""
    status = response.status_code
    if status in _REDIRECT_GET_ONLY:
        if method.upper() not in ("GET", "HEAD"):
            return None
    elif status not in _REDIRECT_SAME_METHOD:
        return None
    location = (response.headers.get("location") or "").strip()
    if not location:
        return None
    try:
        parts = urlsplit(urljoin(current, location))
        host = parts.hostname or ""
        port = parts.port
    except ValueError:
        raise SimpleFINError(OTHER_ORIGIN_SENTENCE)
    if ":" in host:
        host = f"[{host}]"
    if port:
        host = f"{host}:{port}"
    return urlunsplit((parts.scheme, host, parts.path, parts.query, ""))


def _redirect_wait(response: httpx.Response, same_url: bool, tries: int) -> float:
    """Seconds to wait before following: the answer's Retry-After when it is
    a plain number of seconds (capped), else the backoff for a same-URL
    "not ready" answer, else nothing."""
    raw = (response.headers.get("retry-after") or "").strip()
    if raw.isdigit():
        return min(float(raw), RETRY_AFTER_CAP)
    if same_url:
        return REDIRECT_BACKOFF[min(tries, len(REDIRECT_BACKOFF)) - 1]
    return 0.0


def _gave_up(
    follows: int, same_url_tries: int, started: float, status: int | None = None
) -> SimpleFINError:
    """The limit or the deadline was reached while still being redirected."""
    elapsed = _monotonic() - started
    logger.warning(
        "SimpleFIN kept redirecting: last HTTP %s, %d redirect(s) followed, "
        "%d to the same URL, %.1fs",
        status if status is not None else "-",
        follows,
        same_url_tries,
        elapsed,
    )
    if same_url_tries:
        return SimpleFINError(not_ready_sentence(same_url_tries, elapsed))
    return SimpleFINError(
        "SimpleFIN redirected the request too many times, so SlowBooks Pro "
        "stopped following. Try again later."
    )


def _peer_address(response: httpx.Response) -> str | None:
    stream = response.extensions.get("network_stream")
    if stream is None:
        return None
    try:
        info = stream.get_extra_info("server_addr")
    except (OSError, ValueError, AttributeError):
        return None
    if not info:
        return None
    try:
        ipaddress.ip_address(info[0])
    except (ValueError, IndexError, TypeError):
        return None
    return info[0]


def decode_setup_token(setup_token: str) -> str:
    """Base64 setup token → claim URL. HTTPS is enforced."""
    token = (setup_token or "").strip()
    if not token:
        raise SimpleFINError("Setup token is empty")
    try:
        claim_url = base64.b64decode(token, validate=True).decode("utf-8").strip()
    except (binascii.Error, UnicodeDecodeError):
        raise SimpleFINError("That doesn't look like a SimpleFIN setup token")
    if not claim_url.startswith("https://"):
        raise SimpleFINError("Setup token must contain an https claim URL")
    return claim_url


def build_claim_request(claim_url: str) -> dict:
    # Claiming is a bare POST; the response body is the access URL.
    return {"method": "POST", "url": claim_url, "content": b""}


def claim_access_url(setup_token: str) -> str:
    """Exchange a setup token for the permanent access URL (one-time)."""
    claim_url = decode_setup_token(setup_token)
    resp = send(build_claim_request(claim_url))
    if resp.status_code == 402 or resp.status_code >= 500:
        # not a verdict on the token: the bridge did not take the request
        logger.warning("SimpleFIN claim failed: HTTP %s", resp.status_code)
        raise SimpleFINError(status_sentence(resp.status_code))
    if resp.status_code != 200:
        logger.warning("SimpleFIN claim failed: HTTP %s", resp.status_code)
        raise SimpleFINError(
            "The SimpleFIN bridge rejected the token (setup tokens are "
            "single-use — generate a fresh one and try again)"
        )
    access_url = resp.text.strip()
    parts = urlsplit(access_url)
    if parts.scheme != "https" or not parts.username:
        raise SimpleFINError("The bridge returned an unusable access URL")
    return access_url


def _split_credentials(access_url: str) -> tuple[str, tuple[str, str]]:
    """https://user:pass@host/path → (bare URL, (user, pass))."""
    parts = urlsplit(access_url)
    if parts.scheme != "https" or not parts.username:
        raise SimpleFINError("Stored SimpleFIN access URL is invalid — reconnect")
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    bare = urlunsplit((parts.scheme, host, parts.path, parts.query, parts.fragment))
    return bare, (parts.username, parts.password or "")


def _epoch(day: date) -> int:
    return int(datetime.combine(day, time.min, tzinfo=timezone.utc).timestamp())


def build_accounts_request(
    access_url: str,
    start_date: date | None = None,
    end_date: date | None = None,
    balances_only: bool = False,
    accounts: list[str] | None = None,
    floor: date | None = None,
) -> dict:
    """GET {access_url}/accounts, for transactions on or after start_date
    and before end_date (the protocol's end-date is exclusive). With
    balances_only the server sends the accounts and their balances and no
    transactions (the protocol's balances-only=1): Refresh accounts (#905).
    `accounts` (the company's list, None = every account) asks for only
    those; `floor` (the company's first day) raises the start-date to it."""
    bare, auth = _split_credentials(access_url)
    if floor is not None and not balances_only:
        start_date = max(start_date or floor, floor)
    params = {}
    if start_date is not None:
        params["start-date"] = _epoch(start_date)
    if end_date is not None:
        params["end-date"] = _epoch(end_date)
    if balances_only:
        params["balances-only"] = 1
    if accounts is not None:
        # repeated account= parameters, one per id (httpx sends a list so)
        params["account"] = list(accounts)
    return {
        "method": "GET",
        "url": bare.rstrip("/") + "/accounts",
        "params": params,
        "auth": auth,
    }


def fetch_accounts(
    access_url: str,
    start_date: date | None = None,
    end_date: date | None = None,
    balances_only: bool = False,
    accounts: list[str] | None = None,
    floor: date | None = None,
) -> dict:
    """The bridge's answer for one request, with any account the company
    does not sync and any line before its first day left out."""
    if floor is not None and end_date is not None and end_date <= floor:
        # the whole window is before the floor: nothing to ask the bridge for
        return {"errors": [], "accounts": []}
    resp = send(
        build_accounts_request(
            access_url, start_date, end_date, balances_only, accounts, floor
        )
    )
    if resp.status_code == 403:
        # Update token keeps every mapping (#905); disconnecting loses them
        raise SimpleFINError(
            "The SimpleFIN bridge refused the stored credentials — get a "
            "fresh setup token from your SimpleFIN provider and use "
            "Update token in Settings, under Connections, Bank Feeds"
        )
    if resp.status_code != 200:
        logger.warning("SimpleFIN accounts fetch failed: HTTP %s", resp.status_code)
        raise SimpleFINError(status_sentence(resp.status_code))
    try:
        data = resp.json()
    except ValueError:
        raise SimpleFINError("The SimpleFIN bridge returned an unreadable response")
    if not isinstance(data, dict) or not isinstance(data.get("accounts"), list):
        raise SimpleFINError("The SimpleFIN bridge returned an unreadable response")
    return drop_before_floor(only_allowed(data, accounts), floor)


def months_before(day: date, months: int) -> date:
    """The same day `months` calendar months earlier (the last day of that
    month when it is shorter: Mar 31 less 1 month is Feb 28)."""
    index = day.year * 12 + day.month - 1 - months
    year, month = divmod(index, 12)
    month += 1
    for last in (31, 30, 29, 28):
        try:
            return date(year, month, min(day.day, last))
        except ValueError:
            continue
    raise ValueError(day)


def history_windows(
    since: date, until: date, days: int = HISTORY_WINDOW_DAYS
) -> list[tuple[date, date]]:
    """[since, until) cut into slices of at most `days` days, oldest first,
    each a (start-date, end-date) pair for one request."""
    windows = []
    start = since
    while start < until:
        end = min(start + timedelta(days=days), until)
        windows.append((start, end))
        start = end
    return windows


def fetch_history(
    access_url: str,
    since: date,
    until: date,
    accounts: list[str] | None = None,
    floor: date | None = None,
) -> dict:
    """Everything from `since` up to (not including) `until`, one request per
    slice, merged into one answer shaped like fetch_accounts': each account
    once, with its details from the latest slice and the transactions of
    every slice (a transaction two slices both return counted once), and
    each error the server gave once."""
    merged_by_id: dict[str, dict] = {}
    order: list[str] = []
    seen: dict[str, set] = {}
    errors: list[str] = []
    windows = history_windows(since, until)
    if floor is not None:
        windows = [(start, end) for start, end in windows if end > floor]
    if not windows:
        # every slice ends before the floor: one balances-only request still
        # lists the accounts, so the Banking page does not show them as gone
        data = fetch_accounts(access_url, balances_only=True, accounts=accounts)
        return {
            "errors": [str(e) for e in data.get("errors", []) or []],
            "accounts": [{**a, "transactions": []} for a in data.get("accounts", [])],
            "requests": 1,
        }
    for start, end in windows:
        data = fetch_accounts(
            access_url,
            start_date=start,
            end_date=end,
            accounts=accounts,
            floor=floor,
        )
        for acct in data.get("accounts", []):
            key = str(acct.get("id", ""))
            txns = acct.get("transactions") or []
            if key not in merged_by_id:
                order.append(key)
                seen[key] = set()
                merged = {**acct, "transactions": []}
            else:
                merged = {**acct, "transactions": merged_by_id[key]["transactions"]}
            for txn in txns:
                txn_id = str(txn.get("id", ""))
                if txn_id and txn_id in seen[key]:
                    continue
                if txn_id:
                    seen[key].add(txn_id)
                merged["transactions"].append(txn)
            merged_by_id[key] = merged
        for err in data.get("errors", []) or []:
            if str(err) not in errors:
                errors.append(str(err))
    return {
        "errors": errors,
        "accounts": [merged_by_id[k] for k in order],
        "requests": len(windows),
    }


def account_summaries(data: dict) -> list[dict]:
    """UI-facing snapshot of the bridge's accounts (no transactions)."""
    out = []
    for acct in data.get("accounts", []):
        org = acct.get("org") or {}
        out.append(
            {
                "id": str(acct.get("id", "")),
                "name": last_four_only(str(acct.get("name", ""))),
                "org": str(org.get("name") or org.get("domain") or ""),
                "currency": str(acct.get("currency", "")),
                "balance": str(acct.get("balance", "")),
            }
        )
    return out


def merge_accounts_cache(
    old_cache: list, summaries: list[dict], mapped_ids
) -> list[dict]:
    """The account list the page shows (#905): the bridge's accounts as it
    reports them now, then each mapped account it no longer reports, kept
    from the earlier list with gone=True, so the row can be moved to another
    account or unmapped rather than vanishing with its mapping still saved.
    A gone account nothing is mapped from any more is dropped."""
    out = [dict(a, gone=False) for a in summaries]
    present = {a["id"] for a in out}
    mapped = {str(i) for i in mapped_ids}
    kept = set()
    for old in old_cache if isinstance(old_cache, list) else []:
        if not isinstance(old, dict):
            continue
        sf_id = str(old.get("id", ""))
        if sf_id in present or sf_id not in mapped or sf_id in kept:
            continue
        kept.add(sf_id)
        out.append(
            {
                "id": sf_id,
                "name": str(old.get("name", "")),
                "org": str(old.get("org", "")),
                "currency": str(old.get("currency", "")),
                "balance": str(old.get("balance", "")),
                "gone": True,
            }
        )
    for sf_id in sorted(mapped - present - kept):
        # mapped, and in no list this connection has seen
        out.append(
            {
                "id": sf_id,
                "name": sf_id,
                "org": "",
                "currency": "",
                "balance": "",
                "gone": True,
            }
        )
    return out


def parse_feed_last_sync(raw: str) -> dict[str, str]:
    """Settings JSON → {simplefin_account_id: ISO time of its last sync}."""
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v) for k, v in data.items() if isinstance(v, str) and v}


def feed_start(today: date, last_sync: str) -> date:
    """Where one feed's sync begins: RESYNC_OVERLAP_DAYS before its own last
    sync, or FIRST_SYNC_DAYS back for a feed that has never synced."""
    if last_sync:
        try:
            last = date.fromisoformat(last_sync[:10])
            return last - timedelta(days=RESYNC_OVERLAP_DAYS)
        except ValueError:
            pass
    return today - timedelta(days=FIRST_SYNC_DAYS)


def to_import_rows(
    sf_account: dict, reverse_signs: bool = False
) -> tuple[list[dict], list[str]]:
    """SimpleFIN transactions → the dict shape import_transactions expects.

    The protocol says a positive amount is money deposited into the
    account, and that is how amounts are read. Some bank connections
    report an account the other way round (a checking account presented
    as a liability: negative balance, deposits negative); the account
    object has no type field to detect it by, so the person says so per
    feed and reverse_signs flips every amount.

    Skips pending transactions (their ids are not stable until posted).
    """
    rows, errors = [], []
    name = str(sf_account.get("name", "")) or str(sf_account.get("id", ""))
    for txn in sf_account.get("transactions", []):
        if txn.get("pending"):
            continue
        txn_id = str(txn.get("id", "")).strip()
        posted = txn.get("posted") or txn.get("transacted_at")
        try:
            amount = Decimal(str(txn.get("amount", "")))
            txn_date = datetime.fromtimestamp(int(posted), tz=timezone.utc).date()
        except (InvalidOperation, TypeError, ValueError, OSError, OverflowError):
            errors.append(f"{name}: skipped a transaction with malformed data")
            continue
        if not txn_id:
            errors.append(f"{name}: skipped a transaction without a stable id")
            continue
        if reverse_signs:
            amount = -amount
        rows.append(
            {
                "fitid": txn_id,
                "date": txn_date,
                "amount": amount,
                "payee": str(txn.get("payee") or txn.get("description") or ""),
                "memo": str(txn.get("memo") or txn.get("description") or ""),
                "type": "",
            }
        )
    return rows, errors


def parse_account_map(raw: str) -> dict[str, int]:
    """Settings JSON → {simplefin_account_id: bank_account_id}."""
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    for key, value in data.items():
        try:
            out[str(key)] = int(value)
        except (TypeError, ValueError):
            continue
    return out


def parse_reversed(raw: str) -> list[str]:
    """Settings JSON → SimpleFIN account ids whose amounts are reversed."""
    try:
        data = json.loads(raw or "[]")
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    return [str(item) for item in data if isinstance(item, (str, int))]


def sync_accounts(
    db: Session,
    data: dict,
    account_map: dict[str, int],
    reversed_ids: frozenset[str] | set[str] = frozenset(),
    since_by_id: dict[str, date] | None = None,
) -> dict:
    """Import every mapped bridge account's transactions. Returns totals,
    and under "synced" the ids the bridge answered for. Accounts in
    reversed_ids have their amounts' signs flipped. With since_by_id, an
    account's transactions from before its own start are left out: one
    request reaches back as far as the feed that needs the most, and each
    feed takes its own window of it (#905)."""
    imported = skipped = 0
    warnings: list[str] = []
    synced: list[str] = []
    by_id = {str(a.get("id", "")): a for a in data.get("accounts", [])}
    for sf_id, bank_account_id in account_map.items():
        sf_account = by_id.get(sf_id)
        if sf_account is None:
            warnings.append(
                "A mapped account was missing from the bridge response "
                "(bank connection may need attention on the SimpleFIN side)"
            )
            continue
        rows, row_errors = to_import_rows(
            sf_account, reverse_signs=sf_id in reversed_ids
        )
        since = (since_by_id or {}).get(sf_id)
        if since is not None:
            rows = [row for row in rows if row["date"] >= since]
        warnings.extend(row_errors)
        synced.append(sf_id)
        result = import_transactions(
            db, bank_account_id, rows, import_source="simplefin"
        )
        imported += result["imported"]
        skipped += result["skipped"]
    for sf_error in data.get("errors", []):
        warnings.append(str(sf_error))
    return {
        "imported": imported,
        "skipped": skipped,
        "warnings": warnings,
        "synced": synced,
    }
