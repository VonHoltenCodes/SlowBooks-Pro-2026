"""A served SlowBooks Pro asks search engines not to list it.

Every response carries "X-Robots-Tag: noindex, nofollow, noarchive" (the
security-header middleware), the HTML shells carry the matching robots meta,
and /robots.txt answers before the sign-in with no company open. robots.txt
allows crawling on purpose: a search engine only reads the noindex on a page
it is allowed to fetch, so a blanket Disallow would keep an address it
already lists in its results.
"""

import os
from pathlib import Path

from fastapi.testclient import TestClient

import app.database as db_module
from app.main import app
from app.services import company_file

# The served-company fixture and its helpers (Server Edition, two companies).
from tests.test_served_companies import (  # noqa: F401
    B_PW,
    _sign_in,
    served as served_fixture,
)

NO_INDEX = "noindex, nofollow, noarchive"
ROOT = Path(__file__).resolve().parent.parent


def _not_indexed(resp):
    assert (
        resp.headers.get("x-robots-tag") == NO_INDEX
    ), f"no X-Robots-Tag on a {resp.status_code} from {resp.request.url.path}"


def _robots_ok(resp):
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/plain")
    lines = [
        line.strip()
        for line in resp.text.splitlines()
        if line.strip() and not line.startswith("#")
    ]
    assert lines == ["User-agent: *", "Allow: /"]
    assert "Disallow: /" not in resp.text
    _not_indexed(resp)


# ---------------------------------------------------------------------------
# The header on every kind of response
# ---------------------------------------------------------------------------


def test_the_app_shell_says_noindex(unauthed_client):
    r = unauthed_client.get("/")
    assert r.status_code == 200
    _not_indexed(r)
    assert '<meta name="robots" content="noindex, nofollow">' in r.text


def test_a_static_file_says_noindex(unauthed_client):
    r = unauthed_client.get("/static/css/style.css")
    assert r.status_code == 200
    _not_indexed(r)


def test_a_missing_static_file_says_noindex(unauthed_client):
    r = unauthed_client.get("/static/css/no-such-file.css")
    assert r.status_code == 404
    _not_indexed(r)


def test_an_api_call_without_credentials_is_a_401_that_says_noindex(
    unauthed_client,
):
    r = unauthed_client.get("/api/customers")
    assert r.status_code == 401
    _not_indexed(r)


def test_a_wrong_bearer_token_is_a_401_that_says_noindex():
    api = TestClient(app)
    api.headers["Authorization"] = "Bearer " + os.urandom(8).hex()
    r = api.get("/api/customers")
    assert r.status_code == 401
    _not_indexed(r)


def test_a_signed_in_api_call_says_noindex(client):
    r = client.get("/api/customers")
    assert r.status_code == 200
    _not_indexed(r)


def test_an_api_token_call_says_noindex(client):
    created = client.post("/api/tokens", json={"label": "ro", "role": "readonly"})
    assert created.status_code == 201, created.text
    api = TestClient(app)  # cookie-less, so the Bearer path authenticates
    api.headers["Authorization"] = "Bearer " + created.json()["token"]
    r = api.get("/api/customers")
    assert r.status_code == 200, r.text
    _not_indexed(r)


def test_a_404_says_noindex(client):
    r = client.get("/api/customers/999999")
    assert r.status_code == 404
    _not_indexed(r)


def test_a_redirect_says_noindex(unauthed_client):
    r = unauthed_client.get("/analytics", follow_redirects=False)
    assert r.status_code == 307
    _not_indexed(r)


def test_the_sign_in_status_says_noindex(unauthed_client):
    r = unauthed_client.get("/api/auth/status")
    _not_indexed(r)


def test_the_pay_and_portal_pages_say_noindex_even_for_a_bad_link(unauthed_client):
    for path in ("/pay/not-a-real-link", "/portal/not-a-real-link"):
        r = unauthed_client.get(path)
        assert r.status_code >= 400, path
        _not_indexed(r)


def test_the_portal_and_pay_templates_carry_the_robots_meta():
    meta = '<meta name="robots" content="noindex, nofollow">'
    for rel in (
        "index.html",
        "app/templates/portal/base.html",
        "app/templates/public_pay.html",
    ):
        text = (ROOT / rel).read_text(encoding="utf-8")
        head = text[text.index("<head>") : text.index("</head>")]
        assert meta in head, rel


# ---------------------------------------------------------------------------
# robots.txt
# ---------------------------------------------------------------------------


def test_robots_txt_with_no_sign_in(unauthed_client):
    _robots_ok(unauthed_client.get("/robots.txt", follow_redirects=False))


def test_robots_txt_answers_head(unauthed_client):
    r = unauthed_client.head("/robots.txt")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    _not_indexed(r)


def test_robots_txt_when_signed_in(client):
    _robots_ok(client.get("/robots.txt"))


def test_robots_txt_in_server_edition_before_a_company_is_chosen(
    served_fixture,  # noqa: F811
):
    _robots_ok(TestClient(app).get("/robots.txt", follow_redirects=False))


def test_robots_txt_when_the_company_cannot_be_opened(served_fixture):  # noqa: F811
    """The session's company is gone (its file removed), so the gate answers
    503 for the books; robots.txt still answers, and so does the header."""
    host = served_fixture
    c = TestClient(app)
    assert _sign_in(c, "lee", B_PW, company="bravo.db").status_code == 200
    db_module.forget_company_engines()
    (host / "companies" / "bravo.db").unlink()
    refused = c.get("/api/settings")
    assert refused.status_code == 503, refused.text
    _not_indexed(refused)
    _robots_ok(c.get("/robots.txt", follow_redirects=False))


def test_robots_txt_with_a_locked_company_and_no_database(
    served_fixture, monkeypatch  # noqa: F811
):
    """Every company file is encrypted with a key this server does not
    have, and opening any database fails: robots.txt never needs one."""
    host = served_fixture
    monkeypatch.delenv(company_file.KEY_ENV, raising=False)
    monkeypatch.delenv(company_file.SECRET_ENV, raising=False)
    db_module.forget_company_engines()
    db_module.engine.dispose()
    for name in ("alpha.db", "bravo.db"):
        path = host / "companies" / name
        path.unlink()
        conn = company_file.connect_raw(path, os.urandom(32))
        conn.execute("CREATE TABLE t (x INTEGER)")
        conn.commit()
        conn.close()

    def no_database(*args, **kwargs):
        raise AssertionError("robots.txt opened a database")

    monkeypatch.setattr(db_module, "SessionLocal", no_database)
    _robots_ok(TestClient(app).get("/robots.txt", follow_redirects=False))


# ---------------------------------------------------------------------------
# robots.txt stays out of the API
# ---------------------------------------------------------------------------


def test_robots_txt_is_not_in_the_api():
    assert "/robots.txt" not in app.openapi()["paths"]
    routes = [r for r in app.routes if getattr(r, "path", None) == "/robots.txt"]
    assert routes and all(r.include_in_schema is False for r in routes)
