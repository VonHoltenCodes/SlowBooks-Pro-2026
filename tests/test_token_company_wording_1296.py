"""#1296: an API token belongs to one company, and the refusal says so.

- On a server that keeps several companies, a Bearer token that matches
  nothing in the company the request was answered from gets a 401 saying
  tokens are per company and to name the company with X-SlowBooks-Company.
- That answer is the same, byte for byte, for a secret that matches nothing
  anywhere and for another company's real token: only the company asked is
  searched, and nothing in the answer names a company.
- A single-company server, and a request with no token, keep "Not
  authenticated".
- Settings, API Tokens says a token works in this company only and, on a
  server that serves several companies, shows the header value to send for
  the company in use. The desktop app and a one-company server, which do
  not honor the header, get the sentence alone.
"""

import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.database as db_module
import app.main as main_module
from app.main import TOKEN_COMPANY_REFUSAL, app
from app.routes.api_tokens import issue_token
from app.services import api_token_service
from tests.test_served_companies import (  # noqa: F401  (the fixture and helpers)
    A_PW,
    _sign_in,
    served as served_fixture,
)

HEADER = "X-SlowBooks-Company"
REFUSED = "X-SlowBooks-Token-Refused"
# headers whose value differs between two answers for reasons of their own
_VOLATILE = {"date"}


@pytest.fixture
def served(served_fixture):  # noqa: F811
    """The Server Edition host with two companies, started for alpha.db."""
    return served_fixture


def _token(company, label="script", role="bookkeeper"):
    with db_module.use_company(company):
        with db_module.SessionLocal() as db:
            _, secret = issue_token(db, label=label, role=role, created_by="pat")
    return secret


def _ask(secret, company=None, path="/api/customers"):
    headers = {"Authorization": f"Bearer {secret}"}
    if company:
        headers[HEADER] = company
    return TestClient(app).get(path, headers=headers)


def _answer(r):
    headers = {k: v for k, v in r.headers.items() if k.lower() not in _VOLATILE}
    return r.status_code, r.content, headers


def _unknown():
    return "sbp_" + secrets.token_urlsafe(32)


def test_the_refusal_says_tokens_are_per_company(served):
    in_bravo = _token("bravo.db")
    r = _ask(in_bravo)  # no header: answered from alpha.db, where it is not
    assert r.status_code == 401
    assert r.json() == {"detail": TOKEN_COMPANY_REFUSAL}
    assert r.headers.get(REFUSED) == "1"
    assert HEADER in TOKEN_COMPANY_REFUSAL
    for name in ("Alpha", "Bravo", "alpha.db", "bravo.db"):
        assert name not in r.text
        assert all(name not in v for v in r.headers.values())


@pytest.mark.parametrize("company", [None, "alpha.db"])
def test_another_companys_token_reads_like_a_wrong_one(served, company):
    in_bravo = _token("bravo.db")
    assert _answer(_ask(in_bravo, company)) == _answer(_ask(_unknown(), company))


def test_a_token_named_to_the_wrong_company_reads_like_a_wrong_one(served):
    in_alpha = _token("alpha.db")
    assert _answer(_ask(in_alpha, "bravo.db")) == _answer(_ask(_unknown(), "bravo.db"))
    assert _ask(in_alpha, "bravo.db").json() == {"detail": TOKEN_COMPANY_REFUSAL}


def test_only_the_company_asked_is_searched(served, monkeypatch):
    # one lookup per request, in the company it names: never a search of the
    # others, so how long the refusal takes says nothing about them either
    looked = []
    real = api_token_service.resolve

    def resolve(bearer):
        looked.append(db_module.served_company())
        return real(bearer)

    monkeypatch.setattr(main_module, "_resolve_api_token", resolve)
    in_bravo = _token("bravo.db")
    assert _ask(in_bravo).status_code == 401
    assert _ask(_unknown()).status_code == 401
    assert looked == [None, None]  # the started company, alpha.db, only


def test_the_token_still_works_in_its_own_company(served):
    in_bravo = _token("bravo.db")
    assert _ask(in_bravo, "bravo.db").status_code == 200


def test_the_sign_in_status_gives_the_same_refusal(served):
    in_bravo = _token("bravo.db")
    r = _ask(in_bravo, path="/api/auth/status")
    assert (r.status_code, r.json()) == (401, {"detail": TOKEN_COMPANY_REFUSAL})
    assert _answer(r) == _answer(_ask(_unknown(), path="/api/auth/status"))


def test_no_token_keeps_not_authenticated(served):
    r = TestClient(app).get("/api/customers")
    assert (r.status_code, r.json()) == (401, {"detail": "Not authenticated"})
    assert REFUSED not in r.headers


def test_a_single_company_server_keeps_not_authenticated(served, monkeypatch):
    monkeypatch.delenv("SLOWBOOKS_SERVER_MODE")
    r = _ask(_unknown())
    assert (r.status_code, r.json()) == (401, {"detail": "Not authenticated"})
    assert r.headers.get(REFUSED) == "1"


def test_whoami_gives_the_screen_the_header_value(served):
    client = TestClient(app)
    assert _sign_in(client, "pat", A_PW).status_code == 200
    assert client.get("/api/whoami").json()["company_file"] == "alpha.db"


def test_the_screen_is_told_when_the_header_is_honored(served, monkeypatch):
    # the screen shows the header only when the sign-in status lists several
    # companies, which it does on a Server Edition host serving them only
    client = TestClient(app)
    assert _sign_in(client, "pat", A_PW).status_code == 200
    assert len(client.get("/api/auth/status").json()["companies"]) > 1
    monkeypatch.delenv("SLOWBOOKS_SERVER_MODE")  # the desktop app
    assert "companies" not in client.get("/api/auth/status").json()


def _screen_js():
    js = (Path(__file__).resolve().parents[1] / "app/static/js/settings.js").read_text(
        encoding="utf-8"
    )
    start = js.index("async _showTokenCompany(status)")
    return js, js[start : js.index("tokenGrantsFollowRole()", start)]


def test_the_api_tokens_screen_says_a_token_is_one_companys():
    js, shown = _screen_js()
    assert 'id="api-token-company"' in js
    assert "SettingsPage._showTokenCompany(status);" in js
    assert "A token works in this company only." in shown
    assert "X-SlowBooks-Company: ${escapeHtml(file)}" in shown


def test_the_header_is_shown_only_where_it_is_honored():
    # the desktop app and a one-company server get the sentence alone: there
    # a header naming another file is answered 421, not by this advice
    _, shown = _screen_js()
    gate = (
        "if (status && Array.isArray(status.companies) && status.companies.length > 1)"
    )
    assert gate in shown
    assert shown.index(gate) < shown.index("API.get('/whoami')")
