"""Round 2 of the email sign-in: the built-in Microsoft app, starting from
the email address, and the key file. Every HTTP call is mocked; nothing
reaches a real provider or DNS."""

import json
import re
import secrets
import shutil
import smtplib
import subprocess
import uuid
from pathlib import Path

import httpx
import pytest

import tests.test_smtp_tls_verify as tls_stub
from app.services import email_errors, email_oauth
from app.services.email_service import send_email
from app.services.settings_service import get_setting_raw
from tests.test_email_oauth import (
    ACCESS_TOKEN,
    ACCOUNT,
    DEVICE_CODE,
    MS_CLIENT_ID,
    USER_CODE,
    device_answer,
    form,
    mock_client,
    token_answer,
)
from tests.test_email_oauth_smtp import last_log_row
from tests.test_smtp_tls_verify import StubSMTP, _configure

pki = tls_stub.pki
trust_ca = tls_stub.trust_ca

BUILTIN = str(uuid.uuid4())


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """No test may open a real connection: the service's own client factory
    fails the test unless a mock client is passed. DNS answers and cached
    tokens are cleared around every test so none leaks into the next."""

    def blocked(*args, **kwargs):
        raise AssertionError("network")

    monkeypatch.setattr(email_oauth.httpx, "Client", blocked)
    email_oauth.forget()
    email_oauth._detect_cache.clear()
    yield
    email_oauth.forget()
    email_oauth._detect_cache.clear()


def test_without_a_built_in_id_microsoft_needs_the_admins_own(db_session, monkeypatch):
    monkeypatch.setattr(email_oauth, "BUILTIN_MS_CLIENT_ID", "")
    with pytest.raises(ValueError):
        email_oauth.start(
            db_session,
            "microsoft",
            "",
            tenant="organizations",
            client=mock_client(lambda r: httpx.Response(500)),
        )
    assert email_oauth.status(db_session)["builtin_ms"] is False


def test_the_built_in_id_starts_a_sign_in_when_none_is_entered(db_session, monkeypatch):
    monkeypatch.setattr(email_oauth, "BUILTIN_MS_CLIENT_ID", BUILTIN)
    recorded = []

    def handler(request):
        recorded.append(form(request))
        return httpx.Response(200, json=device_answer())

    result = email_oauth.start(
        db_session,
        "microsoft",
        "",
        tenant="organizations",
        client=mock_client(handler),
    )
    assert result["user_code"] == USER_CODE
    assert recorded[0]["client_id"] == BUILTIN
    assert get_setting_raw(db_session, email_oauth.K_CLIENT_ID) in ("", None)
    assert email_oauth.status(db_session)["builtin_ms"] is True


def test_the_built_in_id_is_used_to_poll_and_refresh(db_session, monkeypatch):
    monkeypatch.setattr(email_oauth, "BUILTIN_MS_CLIENT_ID", BUILTIN)
    started = []

    def start_handler(request):
        started.append(form(request))
        return httpx.Response(200, json=device_answer())

    email_oauth.start(
        db_session,
        "microsoft",
        "",
        tenant="organizations",
        client=mock_client(start_handler),
    )
    polled = []

    def poll_handler(request):
        polled.append(form(request))
        return httpx.Response(200, json=token_answer())

    result = email_oauth.poll_microsoft(db_session, client=mock_client(poll_handler))
    assert result["status"] == "connected"
    assert polled[0]["client_id"] == BUILTIN
    assert email_oauth.status(db_session)["ms_builtin_in_use"] is True
    email_oauth.forget()
    refreshed = []

    def refresh_handler(request):
        refreshed.append(form(request))
        return httpx.Response(200, json=token_answer())

    account, token = email_oauth.access_token(
        db_session, client=mock_client(refresh_handler)
    )
    assert refreshed[0]["client_id"] == BUILTIN
    assert account == ACCOUNT
    assert token == ACCESS_TOKEN


def test_an_admins_own_app_wins_over_the_built_in_one(db_session, monkeypatch):
    monkeypatch.setattr(email_oauth, "BUILTIN_MS_CLIENT_ID", BUILTIN)
    recorded = []

    def handler(request):
        recorded.append(form(request))
        return httpx.Response(200, json=device_answer())

    email_oauth.start(
        db_session,
        "microsoft",
        MS_CLIENT_ID,
        tenant="organizations",
        client=mock_client(handler),
    )
    assert recorded[0]["client_id"] == MS_CLIENT_ID
    # saved only once the sign-in succeeds
    assert get_setting_raw(db_session, email_oauth.K_CLIENT_ID) in ("", None)
    email_oauth.poll_microsoft(
        db_session,
        client=mock_client(lambda r: httpx.Response(200, json=token_answer())),
    )
    assert get_setting_raw(db_session, email_oauth.K_CLIENT_ID) == MS_CLIENT_ID
    assert email_oauth.ms_client_id(db_session) == MS_CLIENT_ID


def test_admin_consent_needed_gets_its_own_sentence():
    req = email_oauth.build_ms_device_poll("organizations", MS_CLIENT_ID, DEVICE_CODE)

    def handler(request):
        return httpx.Response(
            400,
            json={
                "error": "invalid_grant_x",
                "error_description": (
                    "AADSTS65001: The user or administrator has not consented"
                ),
            },
        )

    with pytest.raises(email_oauth.OAuthError) as e:
        email_oauth._post(mock_client(handler), req, email_oauth.MICROSOFT)
    assert e.value.kind == "consent"
    assert "Grant admin consent" in e.value.sentence()
    assert "AADSTS" not in e.value.sentence()


def test_known_consumer_domains_need_no_lookup():
    got = email_oauth.detect("Gmail.COM")
    assert got["domain"] == "gmail.com"
    assert got["kind"] == "gmail"
    assert got["provider"] == "google"
    assert got["recommend"] == "password"
    assert email_oauth.detect("googlemail.com")["kind"] == "gmail"
    got = email_oauth.detect("outlook.com")
    assert got["kind"] == "outlook"
    assert got["recommend"] == "microsoft"
    assert got["tenant"] == "consumers"
    assert email_oauth.detect("hotmail.co.uk")["recommend"] == "microsoft"
    assert email_oauth.detect("live.com")["kind"] == "outlook"
    assert email_oauth.detect("msn.com")["kind"] == "outlook"


def test_detect_takes_a_domain_and_refuses_a_full_address():
    got = email_oauth.detect("books@gmail.com")
    assert got["domain"] == ""
    assert got["kind"] == "unknown"
    assert got["recommend"] == "password"
    assert got["looked_up"] is False
    got = email_oauth.detect(" outlook.com. ")
    assert got["domain"] == "outlook.com"
    assert got["kind"] == "outlook"
    assert email_oauth.detect("")["kind"] == "unknown"
    assert email_oauth.detect(None)["kind"] == "unknown"


def test_the_microsoft_personal_domains_are_matched_exactly():
    # SR6-3: the allowlist is matched by equality on the normalised domain.
    for domain in (
        "outlook.com",
        "hotmail.com",
        "hotmail.co.uk",
        "hotmail.fr",
        "hotmail.de",
        "hotmail.it",
        "hotmail.es",
        "hotmail.ca",
        "hotmail.com.au",
        "hotmail.com.br",
        "hotmail.co.jp",
        "hotmail.nl",
        "hotmail.be",
        "hotmail.se",
        "live.com",
        "msn.com",
    ):
        got = email_oauth.detect(domain)
        assert got["kind"] == "outlook", domain
        assert got["provider"] == "microsoft", domain
        assert got["recommend"] == "microsoft", domain
        assert got["tenant"] == "consumers", domain


def test_microsoft_look_alikes_are_not_personal_and_take_the_mx_path():
    def fail(request):
        return httpx.Response(503)

    client = mock_client(fail)
    for domain in (
        "outlook.com.evil.example",
        "hotmail.evil.example",
        "evil-outlook.com",
        "outlook.co",
        "myhotmail.com",
        "live.com.example",
    ):
        assert domain not in email_oauth.MS_CONSUMER_DOMAINS, domain
        got = email_oauth.detect(domain, client=client)
        assert got["kind"] == "unknown", domain
        assert got["recommend"] == "password", domain
        assert got["provider"] == "", domain
        assert got["tenant"] == "", domain
        assert got["looked_up"] is False, domain


def test_a_workspace_domain_is_found_by_its_mx():
    def handler(request):
        assert request.url.host == "cloudflare-dns.com"
        assert request.url.params["name"] == "maplestreet.example"
        assert request.url.params["type"] == "MX"
        assert "@" not in str(request.url)
        assert request.headers["accept"] == "application/dns-json"
        return httpx.Response(
            200,
            json={
                "Status": 0,
                "Answer": [
                    {"type": 15, "data": "1 aspmx.l.google.com."},
                    {"type": 15, "data": "5 alt1.aspmx.l.google.com."},
                ],
            },
        )

    got = email_oauth.detect("maplestreet.example", client=mock_client(handler))
    assert got["kind"] == "workspace"
    assert got["recommend"] == "google"
    assert got["looked_up"] is True


def test_a_microsoft_365_domain_is_found_by_its_mx():
    def handler(request):
        return httpx.Response(
            200,
            json={
                "Status": 0,
                "Answer": [
                    {
                        "type": 15,
                        "data": "0 maplestreet-example.mail.protection.outlook.com.",
                    }
                ],
            },
        )

    got = email_oauth.detect("maplestreet.example", client=mock_client(handler))
    assert got["kind"] == "m365"
    assert got["recommend"] == "microsoft"
    assert got["tenant"] == ""


def test_another_provider_offers_the_password():
    def handler(request):
        return httpx.Response(
            200,
            json={
                "Status": 0,
                "Answer": [{"type": 15, "data": "10 mx1.mailhost.example."}],
            },
        )

    got = email_oauth.detect("maplestreet.example", client=mock_client(handler))
    assert got["kind"] == "other"
    assert got["recommend"] == "password"
    assert got["looked_up"] is True


def test_a_failed_lookup_offers_the_password_and_is_not_cached():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503)

    client = mock_client(handler)
    for _ in range(2):
        got = email_oauth.detect("maplestreet.example", client=client)
        assert got["kind"] == "unknown"
        assert got["recommend"] == "password"
        assert got["looked_up"] is False
    assert len(calls) == 2

    def slow(request):
        raise httpx.ConnectTimeout("slow")

    got = email_oauth.detect("maplestreet.example", client=mock_client(slow))
    assert got["kind"] == "unknown"


@pytest.mark.parametrize(
    "body",
    [
        {"Status": 0, "Answer": 5},
        {"Status": 0, "Answer": "x"},
        [],
        "not a dict at all",
    ],
)
def test_a_malformed_dns_answer_offers_the_password_and_is_not_cached(body):
    # SR6-1: a truthy non-list 'Answer' or a non-dict body used to raise a
    # TypeError out of lookup_mx and turn the detect route into a 500. Each
    # malformed answer reads as a failed lookup: the password fallback, no
    # exception, nothing cached.
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=body)

    got = email_oauth.detect("maplestreet.example", client=mock_client(handler))
    assert got["domain"] == "maplestreet.example"
    assert got["kind"] == "unknown"
    assert got["recommend"] == "password"
    assert got["looked_up"] is False
    assert len(calls) == 1
    assert "maplestreet.example" not in email_oauth._detect_cache


def test_an_answer_list_of_junk_items_offers_the_password():
    # SR6-1: every item skipped (not a dict, or 'data' not a string) leaves
    # an empty but valid MX list: the password method, no exception.
    def handler(request):
        return httpx.Response(200, json={"Status": 0, "Answer": [1, {"data": 7}]})

    got = email_oauth.detect("maplestreet.example", client=mock_client(handler))
    assert got["kind"] == "other"
    assert got["recommend"] == "password"
    assert got["looked_up"] is True


def test_lookup_mx_returns_none_on_every_malformed_body():
    bodies = [
        {"Status": 0, "Answer": 5},
        {"Status": 0, "Answer": "x"},
        {"Status": 0},
        [],
    ]
    for body in bodies:

        def handler(request, body=body):
            return httpx.Response(200, json=body)

        assert (
            email_oauth.lookup_mx("maplestreet.example", client=mock_client(handler))
            is None
        ), body

    def junk(request):
        return httpx.Response(200, json={"Status": 0, "Answer": [1, {"data": 7}]})

    assert email_oauth.lookup_mx("maplestreet.example", client=mock_client(junk)) == []


def test_the_detect_route_takes_a_domain_and_never_an_email():
    from app.routes.settings import router

    route = next(
        r
        for r in router.routes
        if getattr(r, "path", "") == "/api/settings/email-oauth/detect"
    )
    names = {p.name for p in route.dependant.query_params}
    assert "domain" in names
    assert "email" not in names


def test_an_answer_is_cached_for_an_hour():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            200,
            json={
                "Status": 0,
                "Answer": [{"type": 15, "data": "1 aspmx.l.google.com."}],
            },
        )

    client = mock_client(handler)
    t = [1000.0]

    def now():
        return t[0]

    email_oauth.detect("maplestreet.example", client=client, now=now)
    email_oauth.detect("maplestreet.example", client=client, now=now)
    assert len(calls) == 1
    t[0] += 3601
    email_oauth.detect("maplestreet.example", client=client, now=now)
    assert len(calls) == 2


def test_classify_mx_and_domain_of():
    assert email_oauth.classify_mx(["ASPMX.L.GOOGLE.COM."]) == "workspace"
    assert email_oauth.classify_mx(["smtp.google.com"]) == "workspace"
    assert email_oauth.classify_mx(["aspmx2.googlemail.com"]) == "workspace"
    assert email_oauth.classify_mx(["x.mail.protection.outlook.com"]) == "m365"
    assert email_oauth.classify_mx(["google.com.evil.example"]) == ""
    assert email_oauth.classify_mx([]) == ""
    assert email_oauth.domain_of("a@b@c.example") == ""
    assert email_oauth.domain_of("nobody") == ""
    assert email_oauth.domain_of("x@Example.COM.") == "example.com"
    assert email_oauth.detect("not an address")["kind"] == "unknown"


def test_the_detect_route_answers_for_an_admin(client, monkeypatch):
    monkeypatch.setattr(
        email_oauth, "lookup_mx", lambda domain, client=None: ["aspmx.l.google.com"]
    )
    r = client.get(
        "/api/settings/email-oauth/detect",
        params={"domain": "maplestreet.example"},
    )
    assert r.status_code == 200
    assert r.json()["kind"] == "workspace"


def test_the_detect_route_answers_200_on_a_malformed_dns_answer(client, monkeypatch):
    # SR6-1 at the route: the mocked DoH answer is malformed, the route must
    # answer 200 with the password fallback, not 500.
    def handler(request):
        return httpx.Response(200, json={"Status": 0, "Answer": 5})

    monkeypatch.setattr(
        email_oauth.httpx,
        "Client",
        lambda *a, **kw: mock_client(handler),
    )
    r = client.get(
        "/api/settings/email-oauth/detect",
        params={"domain": "maplestreet.example"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["kind"] == "unknown"
    assert body["recommend"] == "password"
    assert body["looked_up"] is False


def test_every_email_sign_in_route_is_admin_only():
    from app.routes._roles import require_admin
    from app.routes.settings import router

    paths = [
        route
        for route in router.routes
        if getattr(route, "path", "").startswith("/api/settings/email-oauth/")
    ]
    assert len(paths) >= 8
    for route in paths:
        assert any(
            getattr(d, "call", None) is require_admin
            for d in route.dependant.dependencies
        ), route.path
    assert not any(
        getattr(route, "path", "").endswith("/email-oauth/suggest")
        for route in router.routes
    )


def test_a_refused_password_on_microsoft_points_to_the_sign_in():
    err = smtplib.SMTPAuthenticationError(
        535,
        b"5.7.139 Authentication unsuccessful, basic authentication is disabled.",
    )
    s = email_errors.failure_sentence(err, host="smtp.office365.com")
    assert "Sign in with Microsoft" in s
    assert "is turning off password sign-in" in s
    assert re.search(r"20\d\d", s) is None
    assert "Sign in with Microsoft" in email_errors.failure_sentence(
        err, host="smtp-mail.outlook.com"
    )
    assert (
        email_errors.failure_sentence(err, host="mail.example.com")
        == "The server rejected the username or password \u2014 check both."
    )


def test_an_existing_password_setup_sends_exactly_as_before(db_session, pki, trust_ca):
    stub = StubSMTP(*pki["trusted"])
    try:
        _configure(db_session, stub.port, secrets.token_urlsafe(12))
        ok = send_email(
            db_session,
            to_email="client@example.test",
            subject="Invoice 1001",
            html_body="<p>Invoice 1001</p>",
        )
    finally:
        stub.close()
    assert ok
    assert not any("XOAUTH2" in c.upper() for c in stub.commands)
    assert any(c.upper().startswith("AUTH") for c in stub.commands)
    assert last_log_row(db_session).status == "sent"
    assert get_setting_raw(db_session, "email_auth") in (None, "", "password")


def test_the_key_file_is_read_in_the_browser():
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    root = Path(__file__).resolve().parents[1]
    proc = subprocess.run(
        ["node", "tests/js/email_client_file_probe.js"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout)
    # the probe makes its client ID and secret up at run time and says
    # which it used
    assert got["desktop"] == {
        "ok": True,
        "clientId": got["used"]["clientId"],
        "clientSecret": got["used"]["clientSecret"],
    }
    assert len(got["used"]["clientSecret"]) >= 20
    for key in ("web", "notjson", "empty", "noid", "nosecret", "toobig", "array"):
        assert got[key]["ok"] is False, key
        message = got[key]["message"]
        assert isinstance(message, str) and message, key
    assert "Web application" in got["web"]["message"]
    assert "client secret" in got["nosecret"]["message"]


def test_the_browser_sends_only_the_domain_to_the_detect_route():
    root = Path(__file__).resolve().parents[1]
    js = (root / "app" / "static" / "js" / "email_signin.js").read_text(
        encoding="utf-8"
    )
    assert "email-oauth/detect?domain=" in js
    assert "email-oauth/detect?email=" not in js
    assert "'/settings/email-oauth/detect?domain=' + encodeURIComponent(domain)" in js
    # the Chromium 101 floor: no arrow functions, optional chaining, nullish
    # coalescing or template literals in the file
    for pattern in ("=>", "?.", "??", "`"):
        assert pattern not in js, pattern


def test_the_browser_splits_the_domain_off_the_address_itself(tmp_path):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    root = Path(__file__).resolve().parents[1]
    js_path = (root / "app" / "static" / "js" / "email_signin.js").as_posix()
    probe = tmp_path / "domain_probe.js"
    probe.write_text(
        "globalThis.window = globalThis;\n"
        "require(" + json.dumps(js_path) + ");\n"
        "var d = window.EmailSignIn.domainOfAddress;\n"
        "process.stdout.write(JSON.stringify({\n"
        "  plain: d('Books@Gmail.com'),\n"
        "  spaced: d('  Books@Outlook.COM. '),\n"
        "  twoAt: d('a@b@c.example'),\n"
        "  noAt: d('nobody'),\n"
        "  empty: d(''),\n"
        "  noDot: d('a@localhost'),\n"
        "  spacey: d('a@bad domain.example')\n"
        "}));\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        ["node", str(probe)],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout)
    assert got["plain"] == "gmail.com"
    assert got["spaced"] == "outlook.com"
    assert got["twoAt"] == "c.example"
    assert got["noAt"] == ""
    assert got["empty"] == ""
    assert got["noDot"] == ""
    assert got["spacey"] == ""


def test_the_wizard_text_stays_within_the_browser_floor_and_names_no_date():
    root = Path(__file__).resolve().parents[1]
    js = (root / "app" / "static" / "js" / "email_signin.js").read_text(
        encoding="utf-8"
    )
    assert "Use my own Entra app" in js
    assert "Not right? Choose another" in js
    assert "myaccount.google.com/apppasswords" in js
    assert "Microsoft is turning off password sign-in for Office 365 mail." in js
    line = next(ln for ln in js.splitlines() if "turning off password sign-in" in ln)
    assert re.search(r"20\d\d", line) is None
    css = (root / "app" / "static" / "css" / "email-signin.css").read_text(
        encoding="utf-8"
    )
    assert "color-mix(" not in css
    assert ":has(" not in css
