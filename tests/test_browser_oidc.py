"""Let Chromium enforce SameSite across two sites, without a live provider."""

import json
from urllib.parse import urlsplit, parse_qs
import pytest

pytest.importorskip("playwright.sync_api")
from tests.test_browser_ui import browser  # noqa: E402,F401
from tests.test_oidc import configured  # noqa: E402,F401
from app.services import oidc_client  # noqa: E402


def test_cross_site(browser, configured, client, monkeypatch):
    origin = "https://books.example"
    client.cookies.clear()
    assert client.get("/api/auth/status").json()["oidc_label"]
    monkeypatch.setattr(
        oidc_client,
        "discover",
        lambda cfg: dict(authorization_endpoint="https://id.example/auth"),
    )
    monkeypatch.setattr(oidc_client, "exchange", lambda *args: {})
    monkeypatch.setattr(
        oidc_client, "verify", lambda *args: dict(sub="alice", groups=["staff"])
    )
    page = browser.new_page()

    def serve(route):
        req = route.request
        url = urlsplit(req.url)
        headers = {"content-type": "text/html"}
        if url.hostname == "id.example":
            state = parse_qs(url.query)["state"][0]
            target = origin + "/api/auth/oidc/callback?code=test&state=" + state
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
    finally:
        page.close()
