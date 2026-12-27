"""Let Chromium enforce SameSite across two sites, without a live provider."""

import json
import secrets
import time
from joserfc import jwt
from joserfc.jwk import RSAKey
from authlib.oauth2.rfc7636 import create_s256_code_challenge
from urllib.parse import urlsplit, parse_qs
import pytest

# Authlib uses httpx2 where it is installed, and httpx where it is not
try:
    import httpx2 as httpx
except ImportError:
    import httpx

pytest.importorskip("playwright.sync_api")
from tests.test_browser_ui import browser  # noqa: E402,F401
from tests.test_oidc import configured  # noqa: E402,F401
from app.services import oidc_client, oidc, oidc_users  # noqa: E402


def test_cross_site(browser, configured, client, monkeypatch, db_session):  # noqa: F811
    origin = "https://books.example"
    client.cookies.clear()
    assert client.get("/api/auth/status").json()["oidc_label"]
    issuer = "https://id.example"
    key = RSAKey.generate_key()
    code = secrets.token_urlsafe(24)
    authorization = {}

    def provider(request):
        if request.url.path == "/token":
            fields = parse_qs(request.content.decode())
            assert fields["code"] == [code]
            assert (
                create_s256_code_challenge(fields["code_verifier"][0])
                == authorization["code_challenge"][0]
            )
            now = int(time.time())
            claims = dict(
                iss=issuer,
                sub="alice",
                aud="books",
                nonce=authorization["nonce"][0],
                iat=now,
                exp=now + 60,
                groups=["staff"],
            )
            return httpx.Response(
                200,
                json=dict(
                    access_token=secrets.token_urlsafe(24),
                    id_token=jwt.encode({"alg": "RS256"}, claims, key),
                ),
            )
        raise AssertionError(request.url)

    documents = {
        issuer
        + "/.well-known/openid-configuration": dict(
            issuer=issuer,
            authorization_endpoint=issuer + "/auth",
            token_endpoint=issuer + "/token",
            jwks_uri=issuer + "/keys",
        ),
        issuer + "/keys": dict(keys=[key.as_dict(private=False)]),
    }
    monkeypatch.setattr(oidc_client, "fetch", documents.__getitem__)
    oauth = oidc_client.oauth_client_class()
    monkeypatch.setattr(
        oidc_client,
        "oauth_client_class",
        lambda: lambda *args, **kwargs: oauth(
            *args, **kwargs, transport=httpx.MockTransport(provider)
        ),
    )
    page = browser.new_page()

    def serve(route):
        req = route.request
        url = urlsplit(req.url)
        headers = {"content-type": "text/html"}
        if url.hostname == "id.example":
            authorization.update(parse_qs(url.query))
            state = authorization["state"][0]
            target = origin + "/api/auth/oidc/callback?code=" + code + "&state=" + state
        elif url.path == "/":
            return route.fulfill(body="done", headers=headers)
        else:
            client.cookies.clear()
            result = client.get(
                req.url,
                headers={"cookie": req.header_value("cookie") or ""},
                follow_redirects=False,
            )
            assert result.status_code == 303, result.text
            target = result.headers["location"]
            cookies = result.headers.get_list("set-cookie")
            headers["set-cookie"] = next(c for c in cookies if "Max-Age=0" not in c)
        # Playwright routes only the first request of an HTTP redirect chain.
        route.fulfill(
            headers=headers,
            body=f"<script>location.replace({json.dumps(target)})</script>",
        )

    try:
        page.route("**/*", serve)
        page.goto(origin + "/api/auth/oidc/login")
        page.wait_for_url(origin + "/", timeout=5000)
        cookies = {c["name"]: c for c in page.context.cookies()}
        session = cookies["slowbooks_session"]
        assert session["sameSite"] == "Strict"
        client.cookies.clear()
        result = client.get(
            "/api/auth/status",
            headers={"cookie": "slowbooks_session=" + session["value"]},
        )
        assert result.json()["user"]["role"] == "bookkeeper"
        # Removal on a second verified sign-in revokes the existing browser.
        headers = {"cookie": "slowbooks_session=" + session["value"]}
        client.cookies.clear()
        assert client.get("/api/customers", headers=headers).status_code == 200
        assert (
            oidc_users.sign_in(
                db_session, oidc.settings(), {"sub": "alice", "groups": []}
            )
            is None
        )
        client.cookies.clear()
        assert client.get("/api/customers", headers=headers).status_code == 401
        client.cookies.clear()
        assert not client.get("/api/auth/status", headers=headers).json()[
            "authenticated"
        ]
    finally:
        page.close()
