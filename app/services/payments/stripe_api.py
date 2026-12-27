# ============================================================================
# The requests Stripe Invoicing needs (#1692), and nothing else of Stripe's.
#
# Plain REST through the hardened client the other providers use, not the
# stripe SDK: the SDK keeps the key in a global of the module, where the Pay
# Online link's key already lives, and this key is another one. Every endpoint
# and field used is listed with its documentation page in
# docs/design/stripe-invoicing.md.
#
# The key goes in the Authorization header and nowhere else. No error raised
# here carries it: Stripe's own words about a key quote part of it, so those
# answers get sentences of ours, and what is passed on of any other answer has
# anything shaped like a key taken out.
# ============================================================================

import logging
import re
from typing import Any, Iterator, Optional

import httpx

from app.services.payments._http import hardened_client

logger = logging.getLogger(__name__)

BASE_URL = "https://api.stripe.com"
# The version these requests and answers were read from
# (https://docs.stripe.com/api/versioning). Pinned, so the account's own
# default changes nothing here.
API_VERSION = "2026-12-16.endive"
TIMEOUT = 30.0
# The network, for a test to put a double of Stripe in. None is the real one.
TRANSPORT: Optional[httpx.BaseTransport] = None

# A restricted key starts with rk_live_ or rk_test_
# (https://docs.stripe.com/keys/restricted-api-keys).
_RESTRICTED = re.compile(r"rk_(live|test)_[A-Za-z0-9_-]+")
_PERMISSION = re.compile(r"\brak_([a-z_]{3,60})\b")
_SECRET_SHAPED = re.compile(r"\b(?:sk|rk|pk|whsec)_[^\s\"',;]+")


def key_problem(key: str) -> Optional[str]:
    """Why this cannot be the restricted key, as a sentence that never
    repeats it; None when it can, or is blank (no key)."""
    if not key or _RESTRICTED.fullmatch(key):
        return None
    if key.startswith("sk_"):
        return (
            "Stripe Invoicing takes a restricted key, which starts with rk_. "
            "That was a secret key with access to the whole Stripe account."
        )
    return (
        "A Stripe restricted key starts with rk_live_ or rk_test_. Copy it "
        "again from the Stripe Dashboard."
    )


def is_live(key: str) -> bool:
    return key.startswith("rk_live_")


def scrubbed(text: str) -> str:
    return _SECRET_SHAPED.sub("[key]", text or "")


class StripeProblem(Exception):
    """A request that did not do what was asked. `sentence` is for the
    person; `lost` says Stripe may have done it all the same."""

    def __init__(
        self,
        sentence: str,
        *,
        lost: bool = False,
        answered: bool = True,
        status: int = 0,
        code: str = "",
    ):
        super().__init__(sentence)
        self.sentence = sentence
        self.lost = lost
        # an answer came back, so Stripe keeps it for the idempotency key
        self.answered = answered
        self.status = status
        self.code = code


def _flat(params: Any, prefix: str = "") -> Iterator[tuple[str, str]]:
    """Stripe's form encoding: a[b]=c, and a[]=b for each of a list."""
    if isinstance(params, dict):
        for key, value in params.items():
            yield from _flat(value, f"{prefix}[{key}]" if prefix else str(key))
    elif isinstance(params, (list, tuple)):
        for value in params:
            yield from _flat(value, f"{prefix}[]")
    elif isinstance(params, bool):
        yield prefix, "true" if params else "false"
    elif params is not None:
        yield prefix, str(params)


def _problem(status: int, body: Any) -> StripeProblem:
    error = body.get("error") if isinstance(body, dict) else None
    error = error if isinstance(error, dict) else {}
    code = str(error.get("code") or "")
    if status == 401:
        return StripeProblem(
            "Stripe did not accept the restricted key. It may have been revoked "
            "or have expired. An administrator can enter a new one under "
            "Settings → Connections → Online Payments.",
            status=status,
            code=code,
        )
    if status == 403:
        # Stripe's sentence quotes the key; the permission's name is taken out
        # of it by its shape and nothing else is
        named = _PERMISSION.search(str(error.get("message") or ""))
        which = f" (Stripe calls it {named.group(1)})" if named else ""
        return StripeProblem(
            f"The restricted key does not have a permission this needs{which}. The "
            "setup guide lists them; change the key's permissions in the Stripe "
            "Dashboard and try again.",
            status=status,
            code=code,
        )
    if status == 429:
        return StripeProblem(
            "Stripe is taking no more requests for the moment. Try again in a "
            "minute.",
            status=status,
            code=code,
        )
    if status == 409:
        return StripeProblem(
            "Stripe is still working on the same request.",
            lost=True,
            status=status,
            code=code,
        )
    if status >= 500:
        return StripeProblem(
            "Stripe had a problem of its own and did not say whether it did "
            "what was asked.",
            lost=True,
            status=status,
            code=code,
        )
    said = scrubbed(str(error.get("message") or "")).strip()[:300]
    return StripeProblem(
        f"Stripe refused: {said}" if said else "Stripe refused the request.",
        status=status,
        code=code,
    )


class StripeApi:
    """One connection's worth of requests, with the company's key."""

    def __init__(self, key: str):
        self._key = key
        self.livemode = is_live(key)

    def __repr__(self) -> str:
        return f"<StripeApi {'live' if self.livemode else 'test'}>"

    def _send(
        self, method: str, path: str, params: Optional[dict], idempotency_key: str = ""
    ) -> dict:
        headers = {
            "Authorization": f"Bearer {self._key}",
            "Stripe-Version": API_VERSION,
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        pairs = list(_flat(params or {}))
        try:
            with hardened_client(TIMEOUT, TRANSPORT) as client:
                if method == "POST":
                    # form-encoded by hand: httpx takes no list of pairs as data
                    headers["Content-Type"] = "application/x-www-form-urlencoded"
                    response = client.request(
                        method,
                        BASE_URL + path,
                        headers=headers,
                        content=str(httpx.QueryParams(pairs)).encode("ascii"),
                    )
                else:
                    response = client.request(
                        method, BASE_URL + path, headers=headers, params=pairs
                    )
        except httpx.ConnectError:
            # never reached Stripe, so nothing was done there
            raise StripeProblem(
                "Stripe could not be reached. Check the internet connection and "
                "try again.",
                answered=False,
            ) from None
        except httpx.HTTPError:
            raise StripeProblem(
                "The connection to Stripe was lost before it answered.",
                lost=True,
                answered=False,
            ) from None
        try:
            body = response.json()
        except ValueError:
            body = None
        if response.status_code >= 400:
            problem = _problem(response.status_code, body)
            logger.warning(
                "Stripe answered %s to %s %s (%s)",
                response.status_code,
                method,
                path,
                problem.code or "no code",
            )
            raise problem
        if not isinstance(body, dict):
            raise StripeProblem("Stripe's answer could not be read.", lost=True)
        return body

    def get(self, path: str, **params) -> dict:
        return self._send("GET", path, params)

    def post(self, path: str, params: dict, idempotency_key: str) -> dict:
        """Every request that makes or changes something names its key."""
        if not idempotency_key:
            raise ValueError("a POST to Stripe needs an idempotency key")
        return self._send("POST", path, params, idempotency_key)

    def delete(self, path: str) -> dict:
        return self._send("DELETE", path, None)

    def every(self, path: str, **params) -> Iterator[dict]:
        """Each row of a list, page after page
        (https://docs.stripe.com/api/pagination)."""
        after = None
        while True:
            page = self.get(path, limit=100, starting_after=after, **params)
            rows = page.get("data") or []
            yield from rows
            if not page.get("has_more") or not rows:
                return
            after = rows[-1]["id"]
