"""OIDC code flow. Provider URLs come exclusively from configured discovery."""

from urllib.parse import urlsplit
import httpx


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
