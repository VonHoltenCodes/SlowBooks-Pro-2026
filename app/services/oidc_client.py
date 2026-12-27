"""OIDC code flow. Provider URLs come exclusively from configured discovery.

Authlib and joserfc are imported where they are used, never at the top: this
module loads on every install, the desktop app included, and only a server
with OIDC on needs them (oidc.validate_server checks for them at startup).
"""

import json
import time
from urllib.parse import urlsplit
import httpx

# How far this server's clock and the provider's may disagree, in seconds
CLOCK_SKEW = 60
TIMEOUT = 10
# Far more than any provider's discovery document or key set
MAX_ANSWER_BYTES = 512 * 1024
# How long this process uses a discovery document or key set before asking
# again. Keys expire too, so one the provider withdrew stops being accepted.
KEEP_SECONDS = 600
ALGORITHMS = ["RS256", "ES256", "PS256"]


_kept = {}  # address -> (when it stops being used, what was found there)


def forget():
    _kept.clear()


def _recall(url):
    until, value = _kept.get(url, (0, None))
    return value if time.monotonic() < until else None


def _keep(url, value):
    _kept[url] = (time.monotonic() + KEEP_SECONDS, value)
    return value


def fetch(url):
    with httpx.stream(
        "GET",
        url,
        timeout=TIMEOUT,
        follow_redirects=False,
        headers={"Accept": "application/json"},
    ) as response:
        response.raise_for_status()
        body = bytearray()
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) > MAX_ANSWER_BYTES:
                raise ValueError("The provider's answer is too large")
    return json.loads(bytes(body))


def discover(cfg):
    url = cfg.issuer.rstrip("/") + "/.well-known/openid-configuration"
    kept = _recall(url)
    if kept is not None:
        return kept
    metadata = fetch(url)
    if metadata["issuer"] != cfg.issuer:
        raise ValueError("Issuer mismatch")
    for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        u = urlsplit(metadata[key])
        if (
            u.scheme != "https"
            or not u.hostname
            or u.username is not None
            or u.fragment
        ):
            raise ValueError("Invalid provider endpoint")
    return _keep(url, metadata)


def oauth_client_class():
    from authlib.integrations.httpx_client import OAuth2Client

    return OAuth2Client


def client(cfg):
    return oauth_client_class()(
        cfg.client_id,
        cfg.secret,
        scope=cfg.scopes,
        redirect_uri=cfg.redirect,
        code_challenge_method="S256",
        timeout=TIMEOUT,
        follow_redirects=False,
    )


def authorize(cfg, meta, state, nonce, verifier):
    with client(cfg) as oauth:
        url, _ = oauth.create_authorization_url(
            meta["authorization_endpoint"],
            state=state,
            nonce=nonce,
            code_verifier=verifier,
            response_type="code",
        )
        return url


def exchange(cfg, meta, code, verifier):
    with client(cfg) as oauth:
        return oauth.fetch_token(
            meta["token_endpoint"],
            grant_type="authorization_code",
            code=code,
            code_verifier=verifier,
        )


def signing_keys(url, key_id):
    """The provider's keys: the kept ones when they hold the key a token
    names, else fetched, once. A token that names no key is always checked
    against fresh ones, since the kept set cannot be known to cover it."""
    from joserfc.jwk import KeySet

    kept = _recall(url)
    if kept is not None and key_id and any(k.kid == key_id for k in kept):
        return kept
    return _keep(url, KeySet.import_key_set(fetch(url)))


def verify(cfg, meta, tokens, nonce):
    from authlib.oidc.core import CodeIDToken
    from joserfc import jwt

    def keys(token):
        return signing_keys(meta["jwks_uri"], token.headers().get("kid"))

    decoded = jwt.decode(tokens["id_token"], keys, algorithms=ALGORITHMS)
    claims = CodeIDToken(
        decoded.claims,
        decoded.header,
        {"iss": {"value": cfg.issuer}, "aud": {"value": cfg.client_id}},
        {
            "client_id": cfg.client_id,
            "nonce": nonce,
            "access_token": tokens["access_token"],
        },
    )
    claims.validate(leeway=CLOCK_SKEW)
    sub = claims["sub"]
    if (
        not isinstance(sub, str)
        or not sub
        or len(sub) > 255
        or not sub.isascii()
        or "\0" in sub
    ):
        raise ValueError("Invalid OIDC subject")
    return claims
