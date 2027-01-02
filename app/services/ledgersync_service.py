"""LedgerSync bank feed: the calls to LedgerSync's API, and its transactions
as statement lines.

The customer pastes a one-time setup token from LedgerSync's site. It is
traded once for a read-only token that names their LedgerSync client, and
every later call goes from this machine straight to LedgerSync with it. No
key of ours is involved, and nothing passes through a server of ours.
"""

import logging
import re
import threading
import time
from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

import httpx

from app import config
from app.services.feed_names import last_four_only as _last_four_only

logger = logging.getLogger(__name__)

PAGE_SIZE = 500  # the API's maximum
MAX_PAGES = 1000

# LedgerSync asks for one call at a time and at most one a second, and after
# a 429 for a wait of the seconds it names.
MIN_INTERVAL = 1.0
LONGEST_WAIT = 30  # seconds a sync waits when told to; longer is "try later"
_one_at_a_time = threading.Lock()
_last_call = 0.0

# A source with statements and check images and no transactions.
NO_TRANSACTIONS_SOURCE = "FDE"
# How far back a transaction LedgerSync has only now recorded can be dated
# and still be found by a sync that does not read every page.
LATE_DAYS = 30

# What a statement or an image may be, by its own first bytes, and the most
# bytes of one that are read. A statement is a PDF; a real check image was a
# PNG of about 25 KB, and LedgerSync says most are JPEGs.
PDF = "application/pdf"
IMAGE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/tiff")
STATEMENT_MAX_BYTES = 25 * 1024 * 1024
IMAGE_MAX_BYTES = 10 * 1024 * 1024
_MAGIC = (
    (b"%PDF-", PDF),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
    (b"II*\x00", "image/tiff"),
    (b"MM\x00*", "image/tiff"),
)

# What this version imports. Every other account the bank shared (a loan,
# an investment account) is listed and cannot be mapped. LedgerSync says
# what each account is, so a credit card imports into a credit card account
# in the books and a checking or savings account into a bank account.
BANK_TYPES = ("checking", "savings")
CARD_TYPES = ("credit_card",)
IMPORTED_TYPES = BANK_TYPES + CARD_TYPES
IMPORTED_CURRENCY = "USD"

UNREADABLE = "LedgerSync returned an unreadable response."
UNAVAILABLE = "LedgerSync is unavailable right now. Try again later."
NEW_SETUP_TOKEN = "Get a new setup token at LedgerSync and connect with that one."

# Safe in a URL path and in an import id, where ":" separates the parts.
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]*")
# con_<PROVIDER>_<number>: the data provider a bank connection is read through
_CONNECTION_PROVIDER = re.compile(r"con_([A-Za-z0-9]+)_[A-Za-z0-9_.\-]+")
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_US_DATE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")


class LedgerSyncError(Exception):
    """A message safe to show: a sentence of ours, or the one LedgerSync
    writes for its customer. `code` is LedgerSync's error code, if any, and
    `status` the HTTP status of its answer (0 when there was none)."""

    def __init__(self, message: str, code: str = "", status: int = 0):
        super().__init__(message)
        self.code = code
        self.status = status


NO_ANSWER = -1  # the `status` of a call LedgerSync did not answer


class UnreadableTransaction(LedgerSyncError):
    """One account's transactions cannot be imported as LedgerSync sent them."""


class RefusedDocument(LedgerSyncError):
    """A statement or an image that is not kept as it was sent: not the kind
    of file it was asked for as, or too large."""


# Errors that say the whole connection is off, in LedgerSync's own words.
REVOKED = "revoked_api_key"
NOT_ACTIVE = "access_not_active"
CONNECTION_OFF = (REVOKED, NOT_ACTIVE)


def _client(token: str, timeout: float = 30) -> httpx.Client:
    return httpx.Client(
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        timeout=timeout,
        follow_redirects=False,
        trust_env=False,
    )


def _url(path: str) -> str:
    return f"{config.LEDGERSYNC_API_URL.rstrip('/')}/{path}"


@contextmanager
def _turn():
    """One call at a time, and never sooner than MIN_INTERVAL after the one
    before, whichever company or person asked."""
    global _last_call
    with _one_at_a_time:
        wait = _last_call + MIN_INTERVAL - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            yield
        finally:
            _last_call = time.monotonic()


def _send(client, method: str, path: str, **kwargs):
    with _turn():
        return client.request(method, _url(path), **kwargs)


def _retry_after(response) -> int | None:
    """The whole seconds a 429 says to wait, when it says and they are few."""
    value = response.headers.get("Retry-After", "")
    if not value.isascii() or not value.isdigit() or len(value) > 6:
        return None
    return int(value)


def _error(response, what: str, token: str) -> tuple[str, str]:
    """(code, message) of a failed call, which is logged with LedgerSync's
    trace id. The token is in neither the log line nor the message."""
    try:
        body = response.json()["error"]
        code, message = body.get("code"), body.get("message")
    except (ValueError, KeyError, TypeError, AttributeError):
        code = message = None
    code = code if isinstance(code, str) and _ID.fullmatch(code) else ""
    message = message.strip() if isinstance(message, str) else ""
    if token in message:
        message = ""
    logger.warning(
        "LedgerSync %s failed: HTTP %s, code %s, trace %s",
        what,
        response.status_code,
        code or "none",
        response.headers.get("X-LS-Trace-Id", "none")[:100],
    )
    return code, message


def _raise_for(response, what: str, token: str, theirs: bool = False) -> None:
    """Raises for an answer that is not a 200. `theirs` is for a call whose
    refusals LedgerSync writes for its customer (a sign-in link): its
    sentence is the one shown whenever it sent one."""
    if response.status_code == 200:
        return
    code, message = _error(response, what, token)
    if (response.status_code, code) == (401, REVOKED):
        raise LedgerSyncError(
            message or "This connection was removed. Reconnect at LedgerSync.",
            code,
            401,
        )
    if (response.status_code, code) == (403, NOT_ACTIVE):
        raise LedgerSyncError(
            message or "Your LedgerSync account is not active.", code, 403
        )
    if theirs and message:
        raise LedgerSyncError(message[:500], code, response.status_code)
    if response.status_code == 429:
        seconds = _retry_after(response)
        when = f"in {seconds} seconds" if seconds else "later"
        raise LedgerSyncError(
            f"LedgerSync's request limit is reached. Try again {when}.", code, 429
        )
    if response.status_code in (401, 403):
        raise LedgerSyncError(
            "LedgerSync refused the saved token. Disconnect, then connect with a "
            "new setup token from LedgerSync.",
            code,
            response.status_code,
        )
    if response.status_code == 404:
        raise LedgerSyncError(
            "LedgerSync no longer has what was asked for. Refresh accounts and "
            "check where each one imports.",
            code,
            404,
        )
    raise LedgerSyncError(UNAVAILABLE, code, response.status_code)


def _json(response) -> dict:
    try:
        data = response.json(parse_float=Decimal)
    except ValueError:
        raise LedgerSyncError(UNREADABLE) from None
    if not isinstance(data, dict):
        raise LedgerSyncError(UNREADABLE)
    return data


def _get(client, token: str, path: str, what: str, params=None) -> dict:
    try:
        response = _send(client, "GET", path, params=params)
        if response.status_code == 429:
            # a read can be asked again: once, after the wait it names
            seconds = _retry_after(response)
            if seconds is not None and seconds <= LONGEST_WAIT:
                time.sleep(seconds)
                response = _send(client, "GET", path, params=params)
    except httpx.RequestError as exc:
        logger.warning("LedgerSync %s got no answer: %s", what, type(exc).__name__)
        raise LedgerSyncError(
            "Could not reach LedgerSync right now. Try again later.", status=NO_ANSWER
        ) from None
    _raise_for(response, what, token)
    return _json(response)


def _id(value) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise LedgerSyncError("LedgerSync returned an invalid ID.")
    return value


def _text(value) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _pages(token: str, path: str, what: str, params: dict, enough=None) -> list[dict]:
    """Every row of a list, following the opaque cursor. A row changed while
    the pages are read can come twice: the first one read is kept.

    `enough(rows so far, this page)` may end the reading before the last
    page, for a list that is newest first."""
    rows, cursors = {}, set()
    query = {**params, "limit": PAGE_SIZE}
    with _client(token) as client:
        for _ in range(MAX_PAGES):
            data = _get(client, token, path, what, query)
            batch = data.get("data")
            if not isinstance(batch, list) or not isinstance(
                data.get("has_more"), bool
            ):
                raise LedgerSyncError(UNREADABLE)
            for row in batch:
                if not isinstance(row, dict):
                    raise LedgerSyncError(UNREADABLE)
                rows.setdefault(_id(row.get("id")), row)
            if not data["has_more"] or (enough and enough(rows, batch)):
                return list(rows.values())
            cursor = data.get("next_cursor")
            if not isinstance(cursor, str) or not cursor or cursor in cursors:
                raise LedgerSyncError("LedgerSync repeated a page. Try again.")
            cursors.add(cursor)
            query["cursor"] = cursor
    raise LedgerSyncError(
        "There are too many transactions for one sync. Choose a more recent date."
    )


def trade_setup_token(setup_token: str) -> dict:
    """Trade the one-time setup token for the client's read-only token.

    One call, never repeated: when no answer comes back LedgerSync may have
    spent the setup token already, so the way on is a new one."""
    what = "setup token trade"
    try:
        with _client(setup_token) as client:
            # No body, and said so: without Content-Length: 0 the server in
            # front of LedgerSync's API answers 411 with a web page.
            response = _send(client, "POST", "client-token", content=b"")
    except httpx.RequestError as exc:
        logger.warning("LedgerSync %s got no answer: %s", what, type(exc).__name__)
        raise LedgerSyncError(f"LedgerSync did not answer. {NEW_SETUP_TOKEN}") from None
    if response.status_code in (400, 401, 403, 404):
        code, message = _error(response, what, setup_token)
        if response.status_code != 401 and code != NOT_ACTIVE:
            message = ""  # only these two are written for the customer
        raise LedgerSyncError(
            message or f"LedgerSync did not accept this setup token. {NEW_SETUP_TOKEN}",
            code,
        )
    if response.status_code not in (200, 201):
        _raise_for(response, what, setup_token)
    try:
        data = _json(response)
        token = data.get("token")
    except LedgerSyncError:
        data, token = {}, None
    if not usable_token(token):
        raise LedgerSyncError(f"{UNREADABLE} {NEW_SETUP_TOKEN}")
    return {
        "token": token,
        "client_id": _text(data.get("client_id"))[:200],
        "client_name": _text(data.get("client_name"))[:200],
    }


def usable_token(token) -> bool:
    """Whether a token can go in a header: ASCII, no spaces or controls."""
    return (
        isinstance(token, str)
        and 0 < len(token) <= 4096
        and all(32 < ord(c) < 127 for c in token)
    )


def end_token(token: str) -> None:
    """Tell LedgerSync the token is finished with (disconnecting). A token it
    has already ended is as good."""
    what = "disconnect"
    try:
        with _client(token) as client:
            response = _send(client, "DELETE", "client-token")
    except httpx.RequestError as exc:
        logger.warning("LedgerSync %s got no answer: %s", what, type(exc).__name__)
        raise LedgerSyncError("Could not reach LedgerSync right now.") from None
    if response.status_code in (200, 202, 204):
        return
    try:
        _raise_for(response, what, token)
    except LedgerSyncError as exc:
        if exc.code != REVOKED:
            raise


# ---- sign-in links: add a bank, fix a connection ----------------------------
#
# LedgerSync gives the address of a page of its own where the person adds a
# bank or signs in to one again. Anyone who has the address can open it, so
# it goes from LedgerSync's answer to the person's browser and nowhere else:
# it is never kept (no setting, no table) and never written to a log, an
# audit row or an error message. A new one is asked for at every press; one
# token gets 10 an hour, both kinds together, and then a 429.


def _link_address(value) -> str:
    """The address of LedgerSync's page, when it is one a browser can be
    sent to: https, with a host, and nothing a header or a shell would read
    as more than an address."""
    if (
        not isinstance(value, str)
        or not 0 < len(value) <= 4096
        or not all(32 < ord(c) < 127 for c in value)
    ):
        raise LedgerSyncError(UNREADABLE)
    try:
        parts = urlsplit(value)
        host = parts.hostname
    except ValueError:
        raise LedgerSyncError(UNREADABLE) from None
    if parts.scheme != "https" or not host:
        raise LedgerSyncError(UNREADABLE)
    return value


def _link(token: str, path: str, what: str) -> dict:
    """One sign-in link, asked for once. A refusal is not asked again: each
    asking counts against the hour's 10, and the sentence LedgerSync sends
    with a refusal is written for the person, so it is the one raised."""
    try:
        with _client(token) as client:
            # No body, and said so (Content-Length: 0), as the trade does.
            response = _send(client, "POST", path, content=b"")
    except httpx.RequestError as exc:
        logger.warning("LedgerSync %s got no answer: %s", what, type(exc).__name__)
        raise LedgerSyncError(
            "Could not reach LedgerSync right now. Try again later.", status=NO_ANSWER
        ) from None
    if response.status_code not in (200, 201):
        _raise_for(response, what, token, theirs=True)
    data = _json(response)
    return {
        "url": _link_address(data.get("url")),
        "expires_at": _text(data.get("expires_at"))[:40],
        "source": _text(data.get("source"))[:50],
    }


def bank_link(token: str) -> dict:
    """LedgerSync's page for adding a bank: {"url", "expires_at"}. The link
    works for 4 hours. Never keep or log "url"."""
    link = _link(token, "client-token/bank-link", "add-a-bank link")
    return {"url": link["url"], "expires_at": link["expires_at"]}


def provider_of(connection_id: str) -> str:
    """The data provider named inside a connection id ("FINICITY" in
    con_FINICITY_41294), or "" when the id does not name one."""
    named = _CONNECTION_PROVIDER.fullmatch(connection_id or "")
    return named.group(1) if named else ""


def fix_link(token: str, connection_id: str) -> dict:
    """LedgerSync's page for signing in to a bank again: {"url",
    "expires_at", "source", "moved"}. The link works for 6 days. Never keep
    or log "url".

    `moved` says LedgerSync now reads this bank through another data
    provider than the one the connection id names (`source` "MX" for
    con_FINICITY_41294): the repair then brings the bank back as a new
    connection whose accounts have new ids, so each needs its bank account
    chosen again. It is known before the person starts, so it is said then."""
    link = _link(
        token,
        f"client-token/connections/{_id(connection_id)}/fix-link",
        "fix-a-connection link",
    )
    provider = provider_of(connection_id)
    link["moved"] = bool(
        link["source"] and provider and link["source"].upper() != provider.upper()
    )
    return link


def _money(value) -> Decimal:
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or abs(amount) >= Decimal("10000000000000"):
            raise ValueError
        if amount != amount.quantize(Decimal("0.01")):
            raise ValueError
        return amount
    except (InvalidOperation, ValueError):
        raise UnreadableTransaction("LedgerSync sent an amount that cannot be read.")


def importable(account: dict) -> bool:
    """Whether an account's transactions are imported, from what LedgerSync
    said it is. Worked out each time the list is read: a list kept by a
    version that imported fewer types says otherwise of an account this
    one takes."""
    return (
        account.get("type") in IMPORTED_TYPES
        and account.get("currency") == IMPORTED_CURRENCY
        and str(account.get("source", "")).upper() != NO_TRANSACTIONS_SOURCE
    )


def register_kind(account: dict) -> str:
    """The kind of account in the books (Account.bank_kind) an account
    imports into: "credit_card" for a credit card, "bank" for the rest."""
    return "credit_card" if account.get("type") in CARD_TYPES else "bank"


def fetch_accounts(token: str) -> list[dict]:
    """Every account the client's banks shared, display fields only."""
    accounts = []
    for row in _pages(token, "accounts", "account list", {}):
        kind = _text(row.get("type")) or "other"
        currency = (_text(row.get("iso_currency_code")) or IMPORTED_CURRENCY).upper()
        try:
            balance = f"{_money(row.get('current_balance')):.2f}"
        except LedgerSyncError:
            balance = ""  # none reported yet; shown as a dash
        connection = row.get("connection_id")
        source = _text(row.get("source"))[:50]
        listed = {"type": kind[:50], "currency": currency[:3], "source": source}
        accounts.append(
            {
                "id": _id(row["id"]),
                "name": _last_four_only(_text(row.get("name")))[:200] or "Account",
                "last_four": _text(row.get("mask"))[-4:],
                "type": kind[:50],
                "currency": currency[:3],
                "balance": balance,
                "connection_id": _id(connection) if connection else "",
                "source": source,
                # its statements and check images come, and no transactions
                "documents": source.upper() == NO_TRANSACTIONS_SOURCE,
                "importable": importable(listed),
            }
        )
    return accounts


def fetch_transactions(
    token: str, account_id: str, today: date, last_first: str = ""
) -> list[dict]:
    """An account's transactions, as LedgerSync lists them: the one it
    recorded last comes first, whatever its date, and one can reach it weeks
    after it posted. So no dates are asked for, and the reading is by page.

    The first sync reads every page. A later one is given `last_first`, the
    id that came first at the last complete sync, and stops at the end of a
    page once it has passed that transaction and the page has nothing dated
    in the last LATE_DAYS days."""
    recent = today - timedelta(days=LATE_DAYS)

    def enough(rows, batch):
        if not last_first or last_first not in rows:
            return False
        for row in batch:
            try:
                if row.get("pending") or _posted(row.get("date")) >= recent:
                    return False
            except UnreadableTransaction:
                return False
        return True

    return _pages(
        token,
        f"accounts/{_id(account_id)}/transactions",
        "transaction list",
        {},
        enough,
    )


def read_connections(token: str, connection_ids) -> dict[str, dict]:
    """Each bank connection as LedgerSync describes it, by id, asked once.
    One that cannot be read just now is left out; LedgerSync's own refusal of
    the whole connection is raised."""
    found = {}
    with _client(token, timeout=10) as client:
        for connection_id in sorted(set(connection_ids)):
            try:
                found[connection_id] = _get(
                    client,
                    token,
                    f"connections/{_id(connection_id)}",
                    "connection status",
                )
            except LedgerSyncError as exc:
                if exc.code in CONNECTION_OFF:
                    raise
    return found


def bank_name(connection: dict) -> str:
    """The bank a connection is to, as LedgerSync names it; "" if it does not."""
    institution = connection.get("institution")
    name = institution.get("name") if isinstance(institution, dict) else None
    return _text(name)[:200]


# What a bank connection asks of the person, by LedgerSync's ConnectionStatus.
FIX = "fix"  # a new sign-in repairs it: Fix this connection is offered
CALL_BANK = "call_bank"  # the bank locked the sign-in: the bank first
BANK_DOWN = "bank_down"  # the bank's or LedgerSync's to fix: nothing to do


def repair_state(connection: dict) -> str:
    """What a connection needs: FIX for `requires_action` (they have to act)
    and `disconnected` (stopped until they sign in again); CALL_BANK for a
    `requires_action` whose last error is not theirs to clear with a sign-in
    (`is_user_actionable` false: the bank locked the account, and a new
    sign-in cannot work until the bank has unlocked it); BANK_DOWN for
    `failed`, which is the bank's or LedgerSync's to fix; "" for `active`
    and every other status."""
    status = connection.get("status")
    error = connection.get("last_error")
    if status == "requires_action":
        if isinstance(error, dict) and error.get("is_user_actionable") is False:
            return CALL_BANK
        return FIX
    if status == "disconnected":
        return FIX
    if status == "failed":
        return BANK_DOWN
    return ""


# Where the sign-in is started, said after a FIX line away from the button.
FIX_WHERE = (
    "An administrator starts the sign-in with Fix this connection, in "
    "Settings → Connections → Bank Feeds."
)


def repair_text(state: str, bank: str) -> str:
    """The sentence for a connection in `state`, naming its bank."""
    bank = bank or "A bank"
    if state == FIX:
        return (
            f"{bank} needs you to sign in again. Until then it sends no new "
            "transactions."
        )
    if state == CALL_BANK:
        return (
            f"{bank} needs you to act at the bank itself: call the bank first, "
            "for example to unlock your sign-in. Signing in again cannot work "
            "until the bank has done that, and until then it sends no new "
            "transactions."
        )
    if state == BANK_DOWN:
        return (
            f"{bank} is not answering right now. The problem is at the bank or "
            "at LedgerSync, and signing in again usually does not help. There "
            "is nothing for you to do here."
        )
    return ""


def sign_in_notices(connections: dict[str, dict]) -> list[str]:
    """One line for each bank connection waiting on the person: FIX and
    CALL_BANK (repair_state). A `failed` one is the bank's or LedgerSync's to
    fix, so it asks nothing of them. `connections` is what read_connections
    gave, so one that could not be read says nothing."""
    notices = []
    for connection_id in sorted(connections):
        data = connections[connection_id]
        state = repair_state(data)
        if state == FIX:
            notices.append(f"{repair_text(state, bank_name(data))} {FIX_WHERE}")
        elif state == CALL_BANK:
            notices.append(repair_text(state, bank_name(data)))
    return list(dict.fromkeys(notices))


def _posted(value) -> date:
    """A transaction's posted date. LedgerSync sends it as YYYY-MM-DD from
    some of its sources and as MM/DD/YYYY from others, and says so in its
    API description; both are read, each by its own shape. Anything else is
    not guessed at."""
    try:
        if not isinstance(value, str):
            raise ValueError
        if _ISO_DATE.fullmatch(value):
            return date.fromisoformat(value)
        us = _US_DATE.fullmatch(value)
        if not us:
            raise ValueError
        month, day, year = (int(part) for part in us.groups())
        return date(year, month, day)
    except ValueError:
        raise UnreadableTransaction(
            "LedgerSync sent a transaction whose date cannot be read."
        ) from None


def to_import_rows(transactions: list[dict], account_id: str) -> list[dict]:
    """Posted transactions as statement lines for import_transactions. An
    amount is already signed from the account holder's side, money in
    positive, which is a bank account's own rule here. A credit card's are
    signed the same way, a charge negative and a payment to the card or a
    refund positive, which is a card register's rule too (bank_matching: a
    negative line credits the account, so a charge raises what is owed)."""
    rows = []
    for txn in transactions:
        if txn.get("account_id") != account_id:
            raise UnreadableTransaction(
                "LedgerSync sent a transaction of a different account."
            )
        if txn.get("pending"):
            continue  # its id can change when it posts
        currency = _text(txn.get("iso_currency_code")) or IMPORTED_CURRENCY
        if currency.upper() != IMPORTED_CURRENCY:
            raise UnreadableTransaction(
                "LedgerSync sent a transaction that is not in US dollars."
            )
        fitid = f"ledgersync:{account_id}:{_id(txn.get('id'))}"
        if len(fitid) > 100:  # bank_transactions.import_id; cut, it could repeat
            raise UnreadableTransaction("LedgerSync sent a transaction ID too long.")
        payment = txn.get("payment_meta")
        payment = payment if isinstance(payment, dict) else {}
        description = _text(txn.get("description"))
        payee = (
            _text(txn.get("merchant_name"))
            or _text(payment.get("payee"))
            or _text(payment.get("payer"))
            or description
        )
        rows.append(
            {
                "fitid": fitid,
                "date": _posted(txn.get("date")),
                "amount": _money(txn.get("amount")),
                "payee": payee[:200],
                "memo": description[:500],
                "check_number": txn.get("check_number"),
            }
        )
    return rows


# ---- statements and check images --------------------------------------------


def _date_or_none(value) -> date | None:
    try:
        return _posted(value)
    except UnreadableTransaction:
        return None


def _money_or_none(value) -> Decimal | None:
    if value is None:
        return None
    try:
        return _money(value)
    except LedgerSyncError:
        return None


def _words(value, limit: int) -> str | None:
    return _text(value)[:limit] or None


def fetch_statements(token: str, account_id: str) -> list[dict]:
    """The statements LedgerSync lists for an account that have a PDF,
    newest first by their own date. LedgerSync lists at most the 50 most
    recent and orders them by id as text, so the order is made here. An
    account with no statement feed lists none."""
    out = []
    path = f"accounts/{_id(account_id)}/statements"
    for row in _pages(token, path, "statement list", {}):
        if not row.get("download_url"):
            continue  # listed, with no file to bring
        external_id = _id(row["id"])
        if len(external_id) > 100:
            continue
        out.append(
            {"id": external_id, "date": _date_or_none(row.get("statement_date"))}
        )
    out.sort(key=lambda s: (s["date"] or date.min, s["id"]), reverse=True)
    return out


def fetch_checks(token: str, account_id: str) -> list[dict]:
    """Every check and deposit image LedgerSync lists for an account, in its
    order (the one captured last first). The bank's own fields and what was
    read off the image are kept apart, as LedgerSync sends them."""
    out = []
    path = f"accounts/{_id(account_id)}/checks"
    for row in _pages(token, path, "check image list", {}):
        if row.get("account_id") != account_id:
            raise LedgerSyncError(
                "LedgerSync sent a check image of a different account."
            )
        external_id = _id(row["id"])
        matched = row.get("transaction_id")
        if len(external_id) > 100 or not row.get("download_url"):
            continue
        ocr = row.get("ocr") if isinstance(row.get("ocr"), dict) else {}
        out.append(
            {
                "id": external_id,
                "check_number": _words(row.get("check_number"), 50),
                "amount": _money_or_none(row.get("amount")),
                "payee": _words(row.get("pay_to"), 200),
                "description": _words(row.get("description"), 500),
                "transaction_date": _date_or_none(row.get("transaction_date")),
                # the transaction LedgerSync matched it to, which can change
                "transaction_id": (
                    matched
                    if isinstance(matched, str)
                    and _ID.fullmatch(matched)
                    and len(matched) <= 100
                    else None
                ),
                "ocr_payee": _words(ocr.get("pay_to"), 200),
                "ocr_amount": _money_or_none(ocr.get("amount")),
                "ocr_check_number": _words(ocr.get("check_number"), 50),
                "ocr_bank_name": _words(ocr.get("bank_name"), 200),
                "ocr_check_date": _date_or_none(ocr.get("check_date")),
            }
        )
    return out


def file_type(data: bytes) -> str:
    """What a file is by its own first bytes, or "" for none of the kinds
    kept. What the sender calls it is not asked."""
    for magic, kind in _MAGIC:
        if data.startswith(magic):
            return kind
    return ""


def _read_capped(client, path: str, most: int):
    """One download: (the response, its bytes or None when it is not a 200
    or runs past `most`)."""
    with _turn():
        with client.stream("GET", _url(path), headers={"Accept": "*/*"}) as response:
            if response.status_code != 200:
                response.read()
                return response, None
            parts, size = [], 0
            for part in response.iter_bytes():
                size += len(part)
                if size > most:
                    return response, None
                parts.append(part)
            return response, b"".join(parts)


def _download(token: str, path: str, what: str, kinds: tuple, most: int):
    try:
        with _client(token, timeout=60) as client:
            response, data = _read_capped(client, path, most)
            if response.status_code == 429:
                seconds = _retry_after(response)
                if seconds is not None and seconds <= LONGEST_WAIT:
                    time.sleep(seconds)
                    response, data = _read_capped(client, path, most)
    except httpx.RequestError as exc:
        logger.warning("LedgerSync %s got no answer: %s", what, type(exc).__name__)
        raise LedgerSyncError(
            "Could not reach LedgerSync right now. Try again later.", status=NO_ANSWER
        ) from None
    _raise_for(response, what, token)
    if data is None:
        raise RefusedDocument(
            f"larger than the {most // (1024 * 1024)} MB kept for one file"
        )
    kind = file_type(data)
    if kind not in kinds:
        raise RefusedDocument(
            "not a PDF" if kinds == (PDF,) else "not a PNG, JPEG, GIF or TIFF image"
        )
    return kind, data


def download_statement(token: str, statement_id: str) -> tuple[str, bytes]:
    """A statement's PDF: (its type, its bytes). The address is made here
    from the id; the one LedgerSync sends with the row is not followed."""
    return _download(
        token,
        f"statements/{_id(statement_id)}/download",
        "statement download",
        (PDF,),
        STATEMENT_MAX_BYTES,
    )


def download_check_image(
    token: str, account_id: str, check_id: str
) -> tuple[str, bytes]:
    """A check or deposit image: (its type by its own bytes, its bytes)."""
    return _download(
        token,
        f"accounts/{_id(account_id)}/checks/{_id(check_id)}/download",
        "check image download",
        IMAGE_TYPES,
        IMAGE_MAX_BYTES,
    )
