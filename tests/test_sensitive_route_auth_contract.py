"""Auth contract: every /api route rejects unauthenticated requests.

The session middleware in app.main gates everything except an explicit
exempt list. This test walks the ACTUAL route table and proves the
contract holds for every registered route — so a new router that
accidentally lands outside the middleware (or a future exemption typo
that over-matches) fails CI instead of shipping an open endpoint.

Ported concept from the joelmacklow fork's sensitive-route auth
contract suite, re-derived against this app's route table.
"""

import re

import pytest

import app.main as main_module
from app.main import app, _AUTH_EXEMPT_EXACT, _AUTH_EXEMPT_PREFIXES

# Optional: the payments refactor adds a regex exemption. Tolerate its
# absence so this contract holds on branches with and without it.
_AUTH_EXEMPT_RE = getattr(main_module, "_AUTH_EXEMPT_RE", None)

# Routes that are public BY DESIGN, as (pattern, justification). An exempt
# route matching none of these fails the contract: what authenticates the
# request instead of the session?
_PUBLIC_JUSTIFIED = [
    (re.compile(r"^/api/auth/"), "the auth endpoints themselves"),
    (re.compile(r"^/api/stripe/webhook$"), "provider signature is the auth"),
    (re.compile(r"^/api/mercury/webhook$"), "raw-body HMAC and timestamp authenticate"),
    (
        re.compile(r"^/api/payments/[^/]+/webhook$"),
        "provider signature is the auth",
    ),
    (
        re.compile(r"^/api/payments/[^/]+/create-checkout-session$"),
        "payment_token capability + rate limit",
    ),
]


def _fill_params(path: str) -> str:
    """Substitute path params with plausible literals."""
    return re.sub(r"\{[^}]+\}", "1", path)


def _iter_app_routes(routes):
    """Yield concrete routes across FastAPI versions.

    FastAPI 0.141 wraps each include_router() in an _IncludedRouter that
    carries no .path itself — the real APIRoutes live on its
    .original_router. Older versions put routes directly in app.routes.
    Duck-typed so both shapes work.
    """
    for route in routes:
        if hasattr(route, "path"):
            yield route
        inner = getattr(route, "original_router", None)
        if inner is not None:
            yield from _iter_app_routes(inner.routes)


def _api_routes():
    out = []
    for route in _iter_app_routes(app.routes):
        path = getattr(route, "path", "")
        methods = getattr(route, "methods", None) or set()
        if not path.startswith("/api/"):
            continue
        for method in methods:
            if method in ("HEAD", "OPTIONS"):
                continue
            out.append((method, path))
    return sorted(out)


def _is_exempt(path: str) -> bool:
    filled = _fill_params(path)
    if filled in _AUTH_EXEMPT_EXACT or filled.startswith(_AUTH_EXEMPT_PREFIXES):
        return True
    return bool(_AUTH_EXEMPT_RE and _AUTH_EXEMPT_RE.match(filled))


def test_route_table_is_not_empty():
    """A FastAPI upgrade that changes the route-table shape must fail
    loudly here, not silently empty the parametrized contract below
    (which pytest reports as a single skip)."""
    assert len(_api_routes()) > 100


@pytest.mark.parametrize("method,path", _api_routes())
def test_api_route_auth_contract(unauthed_client, method, path):
    """Non-exempt routes must 401 unauthenticated; exempt routes must
    carry a documented justification above."""
    filled = _fill_params(path)
    if _is_exempt(path):
        assert any(pat.match(filled) for pat, _ in _PUBLIC_JUSTIFIED), (
            f"{method} {path} is exempt from session auth but matches no "
            f"justified-public pattern. If this route is deliberately "
            f"public, add a pattern + justification to _PUBLIC_JUSTIFIED; "
            f"otherwise tighten the exemption in app/main.py."
        )
        return

    resp = unauthed_client.request(method, filled)
    assert resp.status_code == 401, (
        f"{method} {path} returned {resp.status_code} without a session — "
        f"expected 401. Route may be registered outside the auth middleware."
    )


# The firm profile's routes (#1961) sit under /api/auth/, outside the gate,
# so each checks the caller itself. Every one is listed here with what it
# asks for; a new one fails until it is classified. None takes an API token
# (tests/test_firm_staff_1961.py sends a real one to each), and on an
# install with no firm profile all but the first-run pair are not there.
_FIRM_ROUTES = {
    ("GET", "/api/auth/firm/offer"): "first run: says only whether one is offered",
    ("POST", "/api/auth/firm/setup"): "first run: a new install with no company set up",
    ("POST", "/api/auth/firm/login"): "the sign-in itself",
    ("POST", "/api/auth/firm/company-login"): "the sign-in itself",
    ("POST", "/api/auth/firm/password"): "a signed-in firm person",
    # a firm administrator's recovery codes: using one is for somebody who
    # cannot sign in, so it is public like the sign-in (the code is the
    # proof); the set itself is the signed-in administrator's own
    ("POST", "/api/auth/firm/recover"): "the sign-in itself",
    ("POST", "/api/auth/firm/recovery-codes"): "a signed-in firm administrator",
    (
        "POST",
        "/api/auth/firm/recovery-codes/saved",
    ): "a signed-in firm administrator",
    ("POST", "/api/auth/firm/company-setup"): "a signed-in firm administrator",
    ("GET", "/api/auth/firm/staff"): "a signed-in firm administrator",
    ("POST", "/api/auth/firm/staff"): "a signed-in firm administrator",
    ("PUT", "/api/auth/firm/staff/{username}"): "a signed-in firm administrator",
    (
        "POST",
        "/api/auth/firm/staff/{username}/reset-password",
    ): "a signed-in firm administrator",
    ("GET", "/api/auth/firm/activity"): "a signed-in firm administrator",
    ("GET", "/api/auth/firm/company-link"): "a signed-in firm administrator",
    ("POST", "/api/auth/firm/company-link"): "a signed-in firm administrator",
    ("DELETE", "/api/auth/firm/company-link"): "a signed-in firm administrator",
    (
        "POST",
        "/api/auth/firm/staff/{username}/companies",
    ): "a signed-in firm administrator",
    ("GET", "/api/auth/firm/runs/{run_id}"): "a signed-in firm administrator",
    (
        "PUT",
        "/api/auth/firm/staff/{username}/companies/{file}",
    ): "a signed-in firm administrator",
    ("GET", "/api/auth/firm/reset-at-computer"): "the launcher, for its window",
    ("POST", "/api/auth/firm/reset-at-computer"): "the launcher, for its window",
    # an install that already has companies (stage 2)
    ("GET", "/api/auth/firm/convert"): "an administrator signed in to a company",
    ("POST", "/api/auth/firm/convert"): "an administrator signed in to a company",
    ("POST", "/api/auth/firm/companies/survey"): "a signed-in firm administrator",
    ("POST", "/api/auth/firm/companies/prove"): "a signed-in firm administrator",
    ("POST", "/api/auth/firm/companies/bring-in"): "a signed-in firm administrator",
    ("GET", "/api/auth/firm/remove"): "a signed-in firm administrator",
    ("POST", "/api/auth/firm/remove"): "a signed-in firm administrator",
}
_FIRM_FIRST_RUN = {("GET", "/api/auth/firm/offer"), ("POST", "/api/auth/firm/setup")}


def test_every_firm_route_is_classified():
    found = {(m, p) for m, p in _api_routes() if p.startswith("/api/auth/firm")}
    assert found == set(_FIRM_ROUTES)


def _firm_body(path: str) -> dict:
    """A well-formed body for the route, so the answer is the route's own
    and not the validator's. The password is made up each run."""
    from tests import made_up

    word = made_up.password()
    if path.endswith("/firm/setup"):
        return {"firm_name": "A Firm", "username": "morgan", "password": word}
    if path.endswith("/firm/login"):
        return {"username": "morgan", "password": word}
    if path.endswith("/firm/company-login"):
        return {"link": word, "username": "morgan", "password": word}
    if path.endswith("/firm/password"):
        return {"new_password": word}
    if path.endswith("/firm/recover"):
        return {"username": "morgan", "code": word, "new_password": word}
    if path.endswith("/firm/company-setup"):
        return {"company_name": "A Company"}
    if path.endswith("/firm/staff"):
        return {"username": "lee", "role": "readonly"}
    if path.endswith("/companies"):
        return {"action": "look"}
    if path.endswith("/firm/convert"):
        return {
            "firm_name": "A Firm",
            "username": "morgan",
            "password": word,
            "current_password": word,
        }
    if path.endswith("/firm/reset-at-computer"):
        return {"new_password": word}
    if path.endswith("/companies/prove"):
        return {"username": "admin", "password": word}
    if path.endswith("/companies/bring-in"):
        return {"proof": "no-such-run", "companies": {}}
    return {}


@pytest.mark.parametrize("method,path", sorted(_FIRM_ROUTES))
def test_firm_route_contract_without_a_firm_profile(unauthed_client, method, path):
    """On an install with no firm profile: not there (404). The first-run
    pair answers without making anything (this harness's database is not a
    company file, so no firm profile is offered)."""
    filled = _fill_params(path)
    resp = unauthed_client.request(method, filled, json=_firm_body(path))
    if (method, path) == ("GET", "/api/auth/firm/offer"):
        assert (resp.status_code, resp.json()["offered"]) == (200, False)
    elif (method, path) == ("POST", "/api/auth/firm/setup"):
        assert resp.status_code == 409, resp.text
    elif path == "/api/auth/firm/convert":
        # where a firm profile is set up from: nobody is signed in
        assert resp.status_code == 401, resp.text
    else:
        assert (resp.status_code, resp.json()) == (
            404,
            {"detail": "Not Found"},
        ), f"{method} {path} answered {resp.status_code} with no firm profile"
