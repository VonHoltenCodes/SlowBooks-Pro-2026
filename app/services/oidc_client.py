"""OIDC code flow. Provider URLs come exclusively from configured discovery.

Authlib and joserfc are imported where they are used, never at the top: this
module loads on every install, the desktop app included, and only a server
with OIDC on needs them (oidc.validate_server checks for them at startup).
"""

from urllib.parse import urlsplit
import httpx

# How far this server's clock and the provider's may disagree, in seconds
CLOCK_SKEW = 60
ALGORITHMS = ["RS256", "ES256", "PS256"]


def fetch(url):
    response = httpx.get(url, timeout=10)
    response.raise_for_status()
    return response.json()


def discover(cfg):
    metadata = fetch(cfg.issuer.rstrip("/") + "/.well-known/openid-configuration")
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
    return metadata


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
        timeout=10,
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


def verify(cfg, meta, tokens, nonce):
    from authlib.oidc.core import CodeIDToken
    from joserfc import jwt
    from joserfc.jwk import KeySet

    keys = KeySet.import_key_set(fetch(meta["jwks_uri"]))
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
