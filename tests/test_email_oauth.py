"""Sign in with Google or Microsoft for outgoing email.

Every HTTP call goes through httpx.MockTransport; nothing here reaches a
real provider or a real account. The autouse `no_network` fixture makes
any client the service builds on its own fail the test, so a test that
expects a call installs one with `fake_http(handler)` or passes
`client=mock_client(handler)` explicitly.
"""

import asyncio
import base64
import hashlib
import json
import secrets
import string
import time
import urllib.parse
import uuid

import httpx
import pytest

from app.models.settings import Settings
from app.services import email_oauth, email_oauth_keepalive
from app.services.settings_service import (
    SECRET_PLACEHOLDER,
    get_setting_raw,
    set_setting,
)

# Captured before anything patches httpx.Client, so the fakes below always
# build a real client (with a mock transport) no matter what the test does.
REAL_CLIENT = httpx.Client

# Every token, code, secret and password below is made up at run time: no
# literal credential, not even a fake one, is kept in this public repository.


def fake_google_client_id():
    """A Google-shaped client ID (an identifier, not a secret), made up."""
    digits = "".join(secrets.choice(string.digits) for _ in range(12))
    tail = "".join(
        secrets.choice(string.ascii_lowercase + string.digits) for _ in range(32)
    )
    return f"{digits}-{tail}.apps.googleusercontent.com"


GOOGLE_CLIENT_ID = fake_google_client_id()
MS_CLIENT_ID = str(uuid.uuid4())
GOOGLE_SECRET = secrets.token_urlsafe(24)
ACCOUNT = "books@example.test"
AUTH_CODE = "4/" + secrets.token_urlsafe(16)
STATE = secrets.token_urlsafe(12)
DEVICE_CODE = secrets.token_urlsafe(24)
USER_CODE = secrets.token_hex(4).upper()
ACCESS_TOKEN = secrets.token_urlsafe(32)
ACCESS_TOKEN_2 = secrets.token_urlsafe(32)
REFRESH_TOKEN = secrets.token_urlsafe(32)
REFRESH_TOKEN_2 = secrets.token_urlsafe(32)


def mock_client(handler):
    return REAL_CLIENT(transport=httpx.MockTransport(handler))


def form(request):
    return dict(urllib.parse.parse_qsl(request.content.decode()))


def fake_id_token(email=ACCOUNT):
    payload = (
        base64.urlsafe_b64encode(json.dumps({"email": email}).encode("utf-8"))
        .decode("ascii")
        .rstrip("=")
    )
    return "e30." + payload + "." + secrets.token_urlsafe(16)


def device_answer():
    return {
        "device_code": DEVICE_CODE,
        "user_code": USER_CODE,
        "verification_uri": "https://microsoft.com/devicelogin",
        "expires_in": 900,
        "interval": 5,
    }


def token_answer():
    return {
        "access_token": ACCESS_TOKEN,
        "refresh_token": REFRESH_TOKEN,
        "expires_in": 3600,
        "id_token": fake_id_token(),
    }


def ms_client(answer, status=200):
    """A client that answers the device-code start, then `answer` to polls."""

    def handler(request):
        if request.url.path.endswith("/devicecode"):
            return httpx.Response(200, json=device_answer())
        return httpx.Response(status, json=answer)

    return mock_client(handler)


def connect_settings(
    db, provider="google", refresh=REFRESH_TOKEN, client_id=GOOGLE_CLIENT_ID
):
    """A sign-in already finished, as the settings would hold it."""
    set_setting(db, email_oauth.K_METHOD, provider)
    set_setting(db, email_oauth.K_REFRESH, refresh)
    set_setting(db, email_oauth.K_ACCOUNT, ACCOUNT)
    set_setting(db, email_oauth.K_CLIENT_ID, client_id)
    db.commit()


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """No test may open a real connection: the service's own client factory
    fails the test unless one installs `fake_http` or passes a client."""

    def blocked(*args, **kwargs):
        raise AssertionError("network")

    monkeypatch.setattr(email_oauth.httpx, "Client", blocked)
    email_oauth.forget()
    yield
    email_oauth.forget()


@pytest.fixture
def fake_http(monkeypatch):
    """`fake_http(handler)` routes every client the service builds on its
    own through httpx.MockTransport(handler)."""

    def install(handler):
        monkeypatch.setattr(
            email_oauth.httpx,
            "Client",
            lambda *a, **kw: REAL_CLIENT(transport=httpx.MockTransport(handler)),
        )

    return install


# -- pure helpers ----------------------------------------------------------------


def test_smtp_host_for_picks_the_provider_s_server():
    assert email_oauth.smtp_host_for("google") == "smtp.gmail.com"
    assert (
        email_oauth.smtp_host_for("microsoft", "organizations") == "smtp.office365.com"
    )
    assert (
        email_oauth.smtp_host_for("microsoft", "consumers") == "smtp-mail.outlook.com"
    )


def test_host_allowed_only_the_providers_servers():
    assert email_oauth.host_allowed("smtp.gmail.com", "google")
    assert email_oauth.host_allowed("SMTP.Office365.com.", "microsoft")
    assert email_oauth.host_allowed("smtp-mail.outlook.com", "microsoft")
    assert not email_oauth.host_allowed("smtp.gmail.com.attacker.example", "google")
    assert not email_oauth.host_allowed("", "google")
    assert "nothing was sent" in email_oauth.OAuthError("host", "google").sentence()


def test_a_google_token_never_goes_to_microsoft_and_back():
    for host in ("smtp.office365.com", "smtp-mail.outlook.com"):
        assert not email_oauth.host_allowed(host, "google"), host
    assert not email_oauth.host_allowed("smtp.gmail.com", "microsoft")


def test_no_host_is_allowed_for_the_password_or_an_unknown_method():
    for method in ("password", "", "Google", None):
        for host in ("smtp.gmail.com", "smtp.office365.com"):
            assert not email_oauth.host_allowed(host, method), (host, method)


def test_xoauth2_string_is_the_exact_bytes():
    assert (
        email_oauth.xoauth2_string("books@example.test", ACCESS_TOKEN)
        == "user=books@example.test\x01auth=Bearer " + ACCESS_TOKEN + "\x01\x01"
    )


def test_xoauth2_answers_once_then_silence():
    auth = email_oauth.XOAuth2("books@example.test", ACCESS_TOKEN)
    assert auth() == email_oauth.xoauth2_string("books@example.test", ACCESS_TOKEN)
    assert auth() == ""


def test_xoauth2_repr_hides_the_token():
    auth = email_oauth.XOAuth2("books@example.test", ACCESS_TOKEN)
    assert ACCESS_TOKEN not in repr(auth)
    assert "redacted" in repr(auth)


def test_parse_pasted_reads_a_full_redirect_url():
    code, state = email_oauth.parse_pasted(
        f"http://127.0.0.1:53682/?state={STATE}&code={AUTH_CODE}&scope=x"
    )
    assert (code, state) == (AUTH_CODE, STATE)


def test_parse_pasted_reads_a_bare_code():
    code, state = email_oauth.parse_pasted(AUTH_CODE)
    assert (code, state) == (AUTH_CODE, None)


def test_parse_pasted_refuses_a_canceled_sign_in():
    with pytest.raises(email_oauth.OAuthError) as exc:
        email_oauth.parse_pasted("http://127.0.0.1:53682/?error=access_denied")
    assert exc.value.kind == "denied"


def test_parse_pasted_refuses_random_text():
    with pytest.raises(email_oauth.OAuthError) as exc:
        email_oauth.parse_pasted("hello world")
    assert exc.value.kind == "paste"


def test_id_token_email_reads_the_email():
    assert email_oauth.id_token_email(fake_id_token()) == "books@example.test"


def test_id_token_email_returns_empty_on_junk():
    assert email_oauth.id_token_email("not a token") == ""
    assert email_oauth.id_token_email("e30.!!!." + secrets.token_urlsafe(8)) == ""
    assert email_oauth.id_token_email("") == ""


def test_id_token_email_refuses_an_address_with_line_breaks():
    token = fake_id_token("a@b.example\r\nBcc: x@y.example")
    assert email_oauth.id_token_email(token) == ""


def test_the_other_sentence_never_shows_the_detail():
    detail = secrets.token_urlsafe(12)
    exc = email_oauth.OAuthError("other", "google", detail)
    assert detail not in exc.sentence()
    assert detail not in str(exc)


def test_pkce_pair_matches_sha256_of_the_verifier():
    verifier, challenge = email_oauth.pkce_pair()
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    expected = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    assert challenge == expected
    assert "=" not in challenge


def test_check_client_id_accepts_and_refuses():
    assert email_oauth.check_client_id("google", GOOGLE_CLIENT_ID) is None
    assert email_oauth.check_client_id("microsoft", MS_CLIENT_ID) is None
    assert email_oauth.check_client_id("google", "not-a-client-id")
    assert email_oauth.check_client_id("microsoft", "not-a-guid")


def test_check_tenant_accepts_and_refuses():
    assert email_oauth.check_tenant("organizations") is None
    assert email_oauth.check_tenant("consumers") is None
    assert email_oauth.check_tenant(MS_CLIENT_ID) is None
    assert email_oauth.check_tenant("example.test") is None
    assert email_oauth.check_tenant("not valid!")


def test_ms_base_refuses_a_bad_tenant():
    with pytest.raises(email_oauth.OAuthError) as exc:
        email_oauth.ms_base("bad/tenant")
    assert exc.value.kind == "client"


def test_check_client_secret_accepts_and_refuses():
    assert email_oauth.check_client_secret(GOOGLE_SECRET) is None
    assert email_oauth.check_client_secret("")
    assert email_oauth.check_client_secret(
        secrets.token_urlsafe(8) + " " + secrets.token_urlsafe(8)
    )


def test_int_helper_falls_back_on_junk():
    assert email_oauth._int("120", 5) == 120
    assert email_oauth._int(None, 5) == 5
    assert email_oauth._int("soon", 900) == 900
    assert email_oauth._int(3.0, 1) == 3


# -- the Google flow ----------------------------------------------------------------


def test_start_google_returns_a_pkce_auth_url(db_session):
    result = email_oauth.start(db_session, "google", GOOGLE_CLIENT_ID, GOOGLE_SECRET)
    url = result["auth_url"]
    assert url.startswith(email_oauth.GOOGLE_AUTH_URL + "?")
    assert "code_challenge_method=S256" in url
    assert "access_type=offline" in url
    assert "scope=https%3A%2F%2Fmail.google.com%2F+openid+email" in url
    params = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert params["scope"] == [email_oauth.GOOGLE_SCOPE]
    assert params["code_challenge_method"] == ["S256"]
    assert params["access_type"] == ["offline"]
    assert result["redirect"] == "http://127.0.0.1:53682/"


def test_start_google_stores_the_pending_sign_in_encrypted(db_session):
    result = email_oauth.start(db_session, "google", GOOGLE_CLIENT_ID, GOOGLE_SECRET)
    pending = json.loads(get_setting_raw(db_session, email_oauth.K_PENDING))
    row = (
        db_session.query(Settings).filter(Settings.key == email_oauth.K_PENDING).first()
    )
    raw = row.value
    assert raw
    assert pending["verifier"] not in raw
    assert pending["state"] not in raw
    params = urllib.parse.parse_qs(urllib.parse.urlparse(result["auth_url"]).query)
    assert params["state"] == [pending["state"]]


def test_finish_google_exchanges_the_code_and_connects(db_session):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=token_answer())

    email_oauth.start(db_session, "google", GOOGLE_CLIENT_ID, GOOGLE_SECRET)
    pending = json.loads(get_setting_raw(db_session, email_oauth.K_PENDING))
    pasted = (
        f"http://127.0.0.1:53682/?state={pending['state']}&code={AUTH_CODE}&scope=x"
    )
    done = email_oauth.finish_google(db_session, pasted, client=mock_client(handler))
    assert done["connected"] is True
    assert done["account"] == "books@example.test"

    assert len(calls) == 1
    assert calls[0].url == email_oauth.GOOGLE_TOKEN_URL
    data = form(calls[0])
    assert data["grant_type"] == "authorization_code"
    assert data["code"] == AUTH_CODE
    assert data["code_verifier"] == pending["verifier"]
    assert data["redirect_uri"] == "http://127.0.0.1:53682/"
    assert data["client_id"] == GOOGLE_CLIENT_ID
    assert data["client_secret"] == GOOGLE_SECRET

    standing = email_oauth.status(db_session)
    assert standing["connected"] is True
    assert standing["account"] == "books@example.test"
    assert standing["provider"] == "google"
    dumped = json.dumps(standing)
    assert REFRESH_TOKEN not in dumped
    assert GOOGLE_SECRET not in dumped
    assert get_setting_raw(db_session, "smtp_host") == "smtp.gmail.com"
    raw_refresh = (
        db_session.query(Settings).filter(Settings.key == email_oauth.K_REFRESH).first()
    )
    assert raw_refresh.value and raw_refresh.value != REFRESH_TOKEN


def test_finish_google_refuses_a_wrong_state(db_session):
    email_oauth.start(db_session, "google", GOOGLE_CLIENT_ID, GOOGLE_SECRET)
    with pytest.raises(email_oauth.OAuthError) as exc:
        email_oauth.finish_google(
            db_session,
            f"http://127.0.0.1:53682/?state={STATE}&code={AUTH_CODE}",
        )
    assert exc.value.kind == "state"


def test_finish_google_refuses_a_non_ascii_state(db_session):
    email_oauth.start(db_session, "google", GOOGLE_CLIENT_ID, GOOGLE_SECRET)
    with pytest.raises(email_oauth.OAuthError) as exc:
        email_oauth.finish_google(
            db_session, "http://127.0.0.1:53682/?state=caf%C3%A9&code=x"
        )
    assert exc.value.kind in ("paste", "state")


def test_finish_google_refuses_a_bare_code(db_session):
    email_oauth.start(db_session, "google", GOOGLE_CLIENT_ID, GOOGLE_SECRET)
    with pytest.raises(email_oauth.OAuthError) as exc:
        email_oauth.finish_google(db_session, AUTH_CODE)
    assert exc.value.kind == "state"


def test_finish_google_refuses_an_id_token_that_names_no_account(db_session):
    def handler(request):
        answer = token_answer()
        answer["id_token"] = fake_id_token("a@b.example\r\nBcc: x@y.example")
        return httpx.Response(200, json=answer)

    email_oauth.start(db_session, "google", GOOGLE_CLIENT_ID, GOOGLE_SECRET)
    pending = json.loads(get_setting_raw(db_session, email_oauth.K_PENDING))
    pasted = (
        f"http://127.0.0.1:53682/?state={pending['state']}&code={AUTH_CODE}&scope=x"
    )
    with pytest.raises(email_oauth.OAuthError) as exc:
        email_oauth.finish_google(db_session, pasted, client=mock_client(handler))
    assert exc.value.kind == "other"


def test_finish_google_refuses_an_expired_pending_sign_in(db_session):
    real = time.time()
    email_oauth.start(
        db_session, "google", GOOGLE_CLIENT_ID, GOOGLE_SECRET, now=lambda: real
    )
    with pytest.raises(email_oauth.OAuthError) as exc:
        email_oauth.finish_google(
            db_session,
            f"http://127.0.0.1:53682/?state={STATE}&code={AUTH_CODE}",
            now=lambda: real + 700,
        )
    assert exc.value.kind == "pending_expired"


# -- the Microsoft device-code flow ---------------------------------------------------


def test_start_microsoft_returns_the_user_code(db_session):
    result = email_oauth.start(
        db_session,
        "microsoft",
        MS_CLIENT_ID,
        tenant="organizations",
        client=ms_client({}),
    )
    assert result["provider"] == "microsoft"
    assert result["user_code"] == USER_CODE
    assert "device_code" not in result


def test_start_microsoft_clamps_the_device_interval(db_session):
    def handler_for(interval):
        def handler(request):
            if request.url.path.endswith("/devicecode"):
                body = device_answer()
                body["interval"] = interval
                return httpx.Response(200, json=body)
            return httpx.Response(200, json={})

        return handler

    email_oauth.start(
        db_session, "microsoft", MS_CLIENT_ID, client=mock_client(handler_for(0))
    )
    pending = json.loads(get_setting_raw(db_session, email_oauth.K_PENDING))
    assert pending["interval"] == 5

    email_oauth.start(
        db_session, "microsoft", MS_CLIENT_ID, client=mock_client(handler_for(999))
    )
    pending = json.loads(get_setting_raw(db_session, email_oauth.K_PENDING))
    assert pending["interval"] == 60


def test_poll_microsoft_waits_while_the_user_has_not_finished(db_session):
    calls = []

    def handler(request):
        if request.url.path.endswith("/devicecode"):
            return httpx.Response(
                200,
                json={
                    "device_code": DEVICE_CODE,
                    "user_code": USER_CODE,
                    "verification_uri": "https://microsoft.com/devicelogin",
                    "expires_in": 900,
                    "interval": 5,
                },
            )
        calls.append(request)
        return httpx.Response(400, json={"error": "authorization_pending"})

    email_oauth.start(
        db_session, "microsoft", MS_CLIENT_ID, client=mock_client(handler)
    )
    out = email_oauth.poll_microsoft(db_session, client=mock_client(handler))
    assert out == {"status": "waiting"}
    assert len(calls) == 1


def _device_start():
    return httpx.Response(
        200,
        json={
            "device_code": DEVICE_CODE,
            "user_code": USER_CODE,
            "verification_uri": "https://microsoft.com/devicelogin",
            "expires_in": 900,
            "interval": 5,
        },
    )


@pytest.mark.parametrize("finished", [False, True])
def test_a_cancel_during_a_check_in_is_not_written_back(db_session, finished):
    """2.33.0 gate NEW-297: a Cancel pressed while a check-in was waiting on
    Microsoft was undone by that check-in, which wrote the started sign-in
    back (or, had the user just finished at Microsoft, connected it)."""

    def handler(request):
        if request.url.path.endswith("/devicecode"):
            return _device_start()
        email_oauth.cancel(db_session)  # lands while Microsoft is answering
        if finished:
            return httpx.Response(
                200,
                json={
                    "refresh_token": secrets.token_urlsafe(24),
                    "access_token": secrets.token_urlsafe(24),
                    "id_token": fake_id_token(),
                    "expires_in": 3600,
                },
            )
        return httpx.Response(400, json={"error": "authorization_pending"})

    email_oauth.start(
        db_session, "microsoft", MS_CLIENT_ID, client=mock_client(handler)
    )
    with pytest.raises(email_oauth.OAuthError) as refused:
        email_oauth.poll_microsoft(db_session, client=mock_client(handler))
    assert refused.value.kind == "no_pending"
    assert not get_setting_raw(db_session, email_oauth.K_PENDING)
    assert not get_setting_raw(db_session, email_oauth.K_REFRESH)
    assert email_oauth.status(db_session)["connected"] is False


def test_a_check_in_for_a_replaced_sign_in_leaves_the_new_one(db_session):
    """A new code asked for while the old code's check-in is in flight: the
    old check-in does not overwrite the new sign-in."""
    newer = secrets.token_urlsafe(24)
    written = []

    def handler(request):
        if request.url.path.endswith("/devicecode"):
            return _device_start()
        pending = json.loads(get_setting_raw(db_session, email_oauth.K_PENDING))
        pending["device_code"] = newer
        written.append(dict(pending))
        set_setting(db_session, email_oauth.K_PENDING, json.dumps(pending))
        db_session.commit()
        return httpx.Response(400, json={"error": "authorization_pending"})

    email_oauth.start(
        db_session, "microsoft", MS_CLIENT_ID, client=mock_client(handler)
    )
    with pytest.raises(email_oauth.OAuthError):
        email_oauth.poll_microsoft(db_session, client=mock_client(handler))
    saved = json.loads(get_setting_raw(db_session, email_oauth.K_PENDING))
    assert saved == written[0]


def test_a_second_poll_makes_no_http_call(db_session):
    calls = []

    def handler(request):
        if request.url.path.endswith("/devicecode"):
            return httpx.Response(
                200,
                json={
                    "device_code": DEVICE_CODE,
                    "user_code": USER_CODE,
                    "verification_uri": "https://microsoft.com/devicelogin",
                    "expires_in": 900,
                    "interval": 5,
                },
            )
        calls.append(request)
        return httpx.Response(400, json={"error": "authorization_pending"})

    email_oauth.start(
        db_session, "microsoft", MS_CLIENT_ID, client=mock_client(handler)
    )
    assert len(calls) == 0
    first = email_oauth.poll_microsoft(db_session, client=mock_client(handler))
    assert first == {"status": "waiting"}
    assert len(calls) == 1
    second = email_oauth.poll_microsoft(db_session, client=mock_client(handler))
    assert second == {"status": "waiting"}
    assert len(calls) == 1


def test_slow_down_raises_the_poll_interval(db_session):
    email_oauth.start(
        db_session,
        "microsoft",
        MS_CLIENT_ID,
        client=ms_client({"error": "slow_down"}, status=400),
    )
    out = email_oauth.poll_microsoft(
        db_session, client=ms_client({"error": "slow_down"}, status=400)
    )
    assert out == {"status": "waiting"}
    pending = json.loads(get_setting_raw(db_session, email_oauth.K_PENDING))
    assert pending["interval"] == 10


def test_poll_microsoft_connects_and_sets_the_host(db_session):
    email_oauth.start(
        db_session,
        "microsoft",
        MS_CLIENT_ID,
        tenant="organizations",
        client=ms_client(token_answer()),
    )
    out = email_oauth.poll_microsoft(db_session, client=ms_client(token_answer()))
    assert out["status"] == "connected"
    assert out["account"] == "books@example.test"
    assert get_setting_raw(db_session, "smtp_host") == "smtp.office365.com"


def test_consumers_tenant_uses_the_outlook_smtp_host(db_session):
    email_oauth.start(
        db_session,
        "microsoft",
        MS_CLIENT_ID,
        tenant="consumers",
        client=ms_client(token_answer()),
    )
    out = email_oauth.poll_microsoft(db_session, client=ms_client(token_answer()))
    assert out["status"] == "connected"
    assert get_setting_raw(db_session, "smtp_host") == "smtp-mail.outlook.com"


def _ms_sign_in(db_session):
    email_oauth.start(
        db_session,
        "microsoft",
        MS_CLIENT_ID,
        tenant="consumers",
        client=ms_client(token_answer()),
    )
    return email_oauth.poll_microsoft(db_session, client=ms_client(token_answer()))


def test_the_from_address_follows_a_sign_in_with_a_different_mailbox(db_session):
    # the first sign-in filled the From address with its mailbox; a second
    # sign-in with another mailbox must not leave the first one there, or
    # the provider refuses the mail as sent from someone else
    set_setting(db_session, "smtp_user", "first@example.test")
    set_setting(db_session, "smtp_from_email", "First@example.test")
    db_session.commit()
    assert _ms_sign_in(db_session)["account"] == "books@example.test"
    assert get_setting_raw(db_session, "smtp_from_email") == "books@example.test"


def test_an_empty_from_address_takes_the_signed_in_mailbox(db_session):
    _ms_sign_in(db_session)
    assert get_setting_raw(db_session, "smtp_from_email") == "books@example.test"


def test_a_from_address_the_user_chose_is_left_alone(db_session):
    set_setting(db_session, "smtp_user", "first@example.test")
    set_setting(db_session, "smtp_from_email", "billing@example.test")
    db_session.commit()
    _ms_sign_in(db_session)
    assert get_setting_raw(db_session, "smtp_from_email") == "billing@example.test"


def test_a_sign_in_says_when_it_filled_the_from_address(db_session):
    # the Settings page fills its From Email box only on this word
    got = _ms_sign_in(db_session)
    assert got["from_email"] == "books@example.test"
    assert got["from_email_set"] is True


def test_a_sign_in_says_it_left_a_chosen_from_address_alone(db_session):
    set_setting(db_session, "smtp_user", "first@example.test")
    set_setting(db_session, "smtp_from_email", "billing@example.test")
    db_session.commit()
    got = _ms_sign_in(db_session)
    assert got["from_email"] == "billing@example.test"
    assert got["from_email_set"] is False


def test_an_expired_device_code_refuses(db_session):
    email_oauth.start(
        db_session,
        "microsoft",
        MS_CLIENT_ID,
        client=ms_client({"error": "expired_token"}, status=400),
    )
    with pytest.raises(email_oauth.OAuthError) as exc:
        email_oauth.poll_microsoft(
            db_session, client=ms_client({"error": "expired_token"}, status=400)
        )
    assert exc.value.kind == "pending_expired"


def test_a_declined_device_code_refuses(db_session):
    email_oauth.start(
        db_session,
        "microsoft",
        MS_CLIENT_ID,
        client=ms_client({"error": "authorization_declined"}, status=400),
    )
    with pytest.raises(email_oauth.OAuthError) as exc:
        email_oauth.poll_microsoft(
            db_session,
            client=ms_client({"error": "authorization_declined"}, status=400),
        )
    assert exc.value.kind == "denied"


# -- a new sign-in never breaks a working one ----------------------------------------


OTHER_MS_CLIENT_ID = str(uuid.uuid4())
OTHER_GOOGLE_CLIENT_ID = fake_google_client_id()
OTHER_GOOGLE_SECRET = secrets.token_urlsafe(24)


def ms_connected(db, client_id=MS_CLIENT_ID, tenant="organizations"):
    """A Microsoft sign-in already finished with the admin's own app."""
    connect_settings(db, provider="microsoft", client_id=client_id)
    set_setting(db, email_oauth.K_TENANT, tenant)
    db.commit()


def saved_details(db):
    return {
        key: get_setting_raw(db, key)
        for key in (
            email_oauth.K_METHOD,
            email_oauth.K_CLIENT_ID,
            email_oauth.K_TENANT,
            email_oauth.K_SECRET,
            email_oauth.K_REFRESH,
            email_oauth.K_ACCOUNT,
            "smtp_host",
        )
    }


def refresh_request(db):
    """Refresh the access token once; return the form and URL sent."""
    email_oauth.forget()
    sent = []

    def handler(request):
        sent.append((form(request), str(request.url)))
        return httpx.Response(200, json=token_answer())

    email_oauth.access_token(db, client=mock_client(handler))
    assert len(sent) == 1
    return sent[0]


def test_a_canceled_microsoft_sign_in_leaves_the_old_one_working(client, db_session):
    ms_connected(db_session, tenant="contoso.example")
    before = saved_details(db_session)
    email_oauth.start(
        db_session,
        "microsoft",
        OTHER_MS_CLIENT_ID,
        tenant="consumers",
        client=ms_client({}),
    )
    db_session.expire_all()
    assert saved_details(db_session) == before
    r = client.post("/api/settings/email-oauth/cancel")
    assert r.status_code == 200
    db_session.expire_all()
    assert saved_details(db_session) == before
    assert email_oauth.status(db_session)["connected"] is True
    data, url = refresh_request(db_session)
    assert data["client_id"] == MS_CLIENT_ID
    assert "/contoso.example/" in url


def test_a_canceled_google_sign_in_leaves_the_old_one_working(client, db_session):
    connect_settings(db_session)
    set_setting(db_session, email_oauth.K_SECRET, GOOGLE_SECRET)
    db_session.commit()
    before = saved_details(db_session)
    other_secret = OTHER_GOOGLE_SECRET
    r = client.post(
        "/api/settings/email-oauth/start",
        json={
            "provider": "google",
            "client_id": OTHER_GOOGLE_CLIENT_ID,
            "client_secret": other_secret,
        },
    )
    assert r.status_code == 200
    r = client.post("/api/settings/email-oauth/cancel")
    assert r.status_code == 200
    db_session.expire_all()
    assert saved_details(db_session) == before
    data, _url = refresh_request(db_session)
    assert data["client_id"] == GOOGLE_CLIENT_ID
    assert data["client_secret"] == GOOGLE_SECRET


def test_a_switch_to_the_other_provider_abandoned_leaves_the_old_one(db_session):
    connect_settings(db_session)
    before = saved_details(db_session)
    email_oauth.start(
        db_session,
        "microsoft",
        OTHER_MS_CLIENT_ID,
        tenant="consumers",
        client=ms_client({}),
    )
    db_session.expire_all()
    assert saved_details(db_session) == before
    data, _url = refresh_request(db_session)
    assert data["client_id"] == GOOGLE_CLIENT_ID


def test_an_expired_new_sign_in_leaves_the_old_one_working(db_session):
    ms_connected(db_session)
    before = saved_details(db_session)
    real = time.time()
    email_oauth.start(
        db_session,
        "microsoft",
        OTHER_MS_CLIENT_ID,
        tenant="consumers",
        client=ms_client({}),
        now=lambda: real,
    )
    with pytest.raises(email_oauth.OAuthError) as exc:
        email_oauth.poll_microsoft(
            db_session, client=ms_client(token_answer()), now=lambda: real + 2000
        )
    assert exc.value.kind == "pending_expired"
    db_session.expire_all()
    assert saved_details(db_session) == before
    data, _url = refresh_request(db_session)
    assert data["client_id"] == MS_CLIENT_ID


def test_a_finished_new_sign_in_saves_its_details(db_session):
    ms_connected(db_session)
    polled = []

    def handler(request):
        if request.url.path.endswith("/devicecode"):
            return httpx.Response(200, json=device_answer())
        polled.append((form(request), str(request.url)))
        return httpx.Response(200, json=token_answer())

    email_oauth.start(
        db_session,
        "microsoft",
        OTHER_MS_CLIENT_ID,
        tenant="consumers",
        client=mock_client(handler),
    )
    out = email_oauth.poll_microsoft(db_session, client=mock_client(handler))
    assert out["status"] == "connected"
    assert polled[0][0]["client_id"] == OTHER_MS_CLIENT_ID
    assert "/consumers/" in polled[0][1]
    assert get_setting_raw(db_session, email_oauth.K_CLIENT_ID) == OTHER_MS_CLIENT_ID
    assert get_setting_raw(db_session, email_oauth.K_TENANT) == "consumers"
    assert get_setting_raw(db_session, "smtp_host") == "smtp-mail.outlook.com"


def test_a_finished_google_sign_in_saves_the_new_secret(db_session):
    connect_settings(db_session)
    set_setting(db_session, email_oauth.K_SECRET, GOOGLE_SECRET)
    db_session.commit()
    other_secret = OTHER_GOOGLE_SECRET
    sent = []

    def handler(request):
        sent.append(form(request))
        return httpx.Response(200, json=token_answer())

    email_oauth.start(db_session, "google", OTHER_GOOGLE_CLIENT_ID, other_secret)
    pending = json.loads(get_setting_raw(db_session, email_oauth.K_PENDING))
    email_oauth.finish_google(
        db_session,
        f"http://127.0.0.1:53682/?state={pending['state']}&code={AUTH_CODE}",
        client=mock_client(handler),
    )
    assert sent[0]["client_id"] == OTHER_GOOGLE_CLIENT_ID
    assert sent[0]["client_secret"] == other_secret
    assert get_setting_raw(db_session, email_oauth.K_CLIENT_ID) == (
        OTHER_GOOGLE_CLIENT_ID
    )
    assert get_setting_raw(db_session, email_oauth.K_SECRET) == other_secret


def test_starting_google_again_keeps_the_secret_typed_for_it(db_session):
    other_secret = OTHER_GOOGLE_SECRET
    email_oauth.start(db_session, "google", OTHER_GOOGLE_CLIENT_ID, other_secret)
    email_oauth.start(db_session, "google", OTHER_GOOGLE_CLIENT_ID, "")
    pending = json.loads(get_setting_raw(db_session, email_oauth.K_PENDING))
    assert pending["secret"] == other_secret
    assert not get_setting_raw(db_session, email_oauth.K_SECRET)


# -- tokens ------------------------------------------------------------------------


def test_access_token_refreshes_once_and_caches(db_session):
    connect_settings(db_session)
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            200, json={"access_token": ACCESS_TOKEN, "expires_in": 3600}
        )

    account, token = email_oauth.access_token(db_session, client=mock_client(handler))
    assert (account, token) == ("books@example.test", ACCESS_TOKEN)
    account, token = email_oauth.access_token(db_session, client=mock_client(handler))
    assert token == ACCESS_TOKEN
    assert len(calls) == 1


def test_a_rotated_refresh_token_is_saved(db_session):
    connect_settings(db_session)

    def handler(request):
        return httpx.Response(
            200,
            json={
                "access_token": ACCESS_TOKEN_2,
                "refresh_token": REFRESH_TOKEN_2,
                "expires_in": 3600,
            },
        )

    email_oauth.access_token(db_session, client=mock_client(handler))
    assert get_setting_raw(db_session, email_oauth.K_REFRESH) == REFRESH_TOKEN_2


def test_access_token_retries_once_when_the_stored_token_rotated(db_session):
    connect_settings(db_session, refresh=REFRESH_TOKEN)
    calls = []

    def handler(request):
        sent = form(request)["refresh_token"]
        calls.append(sent)
        if sent == REFRESH_TOKEN:
            set_setting(db_session, email_oauth.K_REFRESH, REFRESH_TOKEN_2)
            db_session.commit()
            return httpx.Response(400, json={"error": "invalid_grant"})
        return httpx.Response(
            200,
            json={
                "access_token": ACCESS_TOKEN,
                "refresh_token": REFRESH_TOKEN_2,
                "expires_in": 3600,
            },
        )

    account, token = email_oauth.access_token(db_session, client=mock_client(handler))
    assert (account, token) == ("books@example.test", ACCESS_TOKEN)
    assert calls == [REFRESH_TOKEN, REFRESH_TOKEN_2]


def test_an_invalid_grant_reads_as_expired(db_session):
    connect_settings(db_session)

    def handler(request):
        return httpx.Response(400, json={"error": "invalid_grant"})

    with pytest.raises(email_oauth.OAuthError) as exc:
        email_oauth.access_token(db_session, client=mock_client(handler))
    assert exc.value.kind == "expired"


def test_a_network_failure_says_nothing_of_the_token(db_session):
    connect_settings(db_session)

    def handler(request):
        raise httpx.ConnectError("cannot reach the server")

    with pytest.raises(email_oauth.OAuthError) as exc:
        email_oauth.access_token(db_session, client=mock_client(handler))
    assert exc.value.kind == "network"
    sentence = exc.value.sentence()
    assert REFRESH_TOKEN not in sentence
    assert GOOGLE_SECRET not in sentence


def test_access_token_says_not_connected_after_a_disconnect(db_session):
    set_setting(db_session, "email_auth", "password")
    db_session.commit()
    with pytest.raises(email_oauth.OAuthError) as exc:
        email_oauth.access_token(db_session, "")
    assert exc.value.kind == "not_connected"
    assert "nothing was sent" in exc.value.sentence()


def test_connected_does_not_cache_an_empty_token(db_session):
    email_oauth._cache.clear()
    tokens = {
        "refresh_token": secrets.token_urlsafe(16),
        "expires_in": 3600,
        "id_token": fake_id_token(),
    }
    email_oauth._connected(db_session, "google", tokens, time.time, "")
    assert not any(k[1] == "books@example.test" for k in email_oauth._cache)


# -- the weekly keep-alive of the saved sign-in --------------------------------------


def test_keep_alive_does_nothing_when_not_due(db_session):
    now = time.time()
    set_setting(db_session, email_oauth.K_METHOD, "google")
    set_setting(db_session, email_oauth.K_REFRESH, REFRESH_TOKEN)
    set_setting(db_session, email_oauth.K_REFRESHED, str(int(now)))
    db_session.commit()
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"access_token": ACCESS_TOKEN})

    assert (
        email_oauth.keep_alive(db_session, client=mock_client(handler), now=lambda: now)
        is False
    )
    assert calls == []


def test_keep_alive_refreshes_when_a_week_old(db_session):
    now = time.time()
    set_setting(db_session, email_oauth.K_METHOD, "google")
    set_setting(db_session, email_oauth.K_REFRESH, REFRESH_TOKEN)
    set_setting(db_session, email_oauth.K_REFRESHED, str(int(now - 8 * 24 * 3600)))
    db_session.commit()
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            200, json={"access_token": ACCESS_TOKEN_2, "expires_in": 3600}
        )

    assert (
        email_oauth.keep_alive(db_session, client=mock_client(handler), now=lambda: now)
        is True
    )
    assert len(calls) == 1


def test_keep_alive_does_nothing_when_another_worker_refreshed(db_session, TestSession):
    now = time.time()
    set_setting(db_session, email_oauth.K_METHOD, "google")
    set_setting(db_session, email_oauth.K_REFRESH, REFRESH_TOKEN)
    set_setting(db_session, email_oauth.K_REFRESHED, str(int(now - 8 * 24 * 3600)))
    db_session.commit()
    assert get_setting_raw(db_session, email_oauth.K_REFRESHED)
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"access_token": ACCESS_TOKEN_2})

    other = TestSession()
    try:
        set_setting(other, email_oauth.K_REFRESHED, str(int(now)))
        other.commit()
    finally:
        other.close()
    assert (
        email_oauth.keep_alive(db_session, client=mock_client(handler), now=lambda: now)
        is False
    )
    assert calls == []


def test_keepalive_start_is_off_when_the_switch_says_so(monkeypatch):
    monkeypatch.setenv("SLOWBOOKS_EMAIL_KEEPALIVE", "0")

    async def go():
        return email_oauth_keepalive.start()

    assert asyncio.run(go()) is None


def test_refresh_open_companies_passes_a_company_key(db_session, monkeypatch):
    import app.database as database

    recorded = []

    def recorder(db, company_key, client, now):
        recorded.append(company_key)
        return True

    key = "second-company.sbk"
    monkeypatch.setattr(email_oauth, "keep_alive", recorder)
    monkeypatch.setattr(database, "company_engine_is_open", lambda filename: True)
    monkeypatch.setattr(email_oauth_keepalive, "open_companies", lambda: [key])
    monkeypatch.setattr(database, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)
    assert email_oauth_keepalive.refresh_open_companies() == 1
    assert recorded == [key]


def test_a_failed_refresh_is_logged_and_not_raised(db_session, monkeypatch, caplog):
    import app.database as database

    def recorder(db, company_key, client, now):
        raise email_oauth.OAuthError("expired", "google")

    monkeypatch.setattr(email_oauth, "keep_alive", recorder)
    monkeypatch.setattr(database, "company_engine_is_open", lambda filename: True)
    monkeypatch.setattr(database, "_company_engines", {})
    with caplog.at_level("WARNING", logger="app.services.email_oauth_keepalive"):
        assert email_oauth_keepalive.refresh_open_companies() == 0
    assert "weekly email sign-in refresh failed" in caplog.text


def test_keep_signed_in_runs_refresh_once_and_stops_on_cancel(monkeypatch):
    calls = []
    sleeps = []
    monkeypatch.setattr(
        email_oauth_keepalive, "refresh_open_companies", lambda: calls.append(1)
    )

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) >= 2:
            raise asyncio.CancelledError()

    async def fake_to_thread(fn):
        return fn()

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            email_oauth_keepalive.keep_signed_in(
                sleep=fake_sleep,
                to_thread=fake_to_thread,
                first_delay=0,
                check_seconds=0,
                jitter=0,
            )
        )
    assert len(calls) == 1
    assert sleeps == [0, 0]


# -- disconnecting --------------------------------------------------------------------


def test_disconnect_google_revokes_and_clears(db_session):
    connect_settings(db_session)
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={})

    email_oauth.disconnect(db_session, client=mock_client(handler))
    assert len(calls) == 1
    assert calls[0].url == email_oauth.GOOGLE_REVOKE_URL
    assert form(calls[0])["token"] == REFRESH_TOKEN
    assert not get_setting_raw(db_session, email_oauth.K_REFRESH)
    assert not get_setting_raw(db_session, email_oauth.K_ACCOUNT)
    assert get_setting_raw(db_session, email_oauth.K_METHOD) == "password"
    assert get_setting_raw(db_session, email_oauth.K_CLIENT_ID) == GOOGLE_CLIENT_ID


def test_disconnect_revokes_a_google_sign_in_kept_after_a_switch_to_password(
    db_session,
):
    connect_settings(db_session)
    set_setting(db_session, email_oauth.K_METHOD, "password")
    db_session.commit()
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={})

    email_oauth.disconnect(db_session, client=mock_client(handler))
    assert [c.url for c in calls] == [email_oauth.GOOGLE_REVOKE_URL]
    assert form(calls[0])["token"] == REFRESH_TOKEN
    assert not get_setting_raw(db_session, email_oauth.K_REFRESH)


def test_disconnect_never_sends_a_microsoft_token_to_google(db_session):
    connect_settings(db_session)
    set_setting(db_session, email_oauth.K_CLIENT_ID, str(uuid.uuid4()))
    set_setting(db_session, email_oauth.K_METHOD, "password")
    db_session.commit()
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={})

    email_oauth.disconnect(db_session, client=mock_client(handler))
    assert calls == []
    assert not get_setting_raw(db_session, email_oauth.K_REFRESH)


# -- the routes ------------------------------------------------------------------------


def test_status_route_says_password(client):
    r = client.get("/api/settings/email-oauth/status")
    assert r.status_code == 200
    assert r.json()["method"] == "password"


def test_check_route_answers_each_field(client):
    r = client.post(
        "/api/settings/email-oauth/check",
        json={"provider": "google", "client_id": "not-a-client-id"},
    )
    assert r.status_code == 200
    assert isinstance(r.json()["client_id"], str) and r.json()["client_id"]

    r = client.post(
        "/api/settings/email-oauth/check",
        json={"provider": "google", "client_id": GOOGLE_CLIENT_ID},
    )
    assert r.status_code == 200
    assert r.json()["client_id"] is None


def test_start_google_route_never_shows_the_verifier(client):
    r = client.post(
        "/api/settings/email-oauth/start",
        json={
            "provider": "google",
            "client_id": GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_SECRET,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert "auth_url" in body
    for key in ("verifier", "state", "device_code"):
        assert key not in body


def test_start_microsoft_route_never_shows_the_device_code(client, fake_http):
    def handler(request):
        assert request.url.path.endswith("/devicecode")
        return httpx.Response(200, json=device_answer())

    fake_http(handler)
    r = client.post(
        "/api/settings/email-oauth/start",
        json={
            "provider": "microsoft",
            "client_id": MS_CLIENT_ID,
            "tenant": "organizations",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["user_code"] == USER_CODE
    for key in ("device_code", "verifier", "state"):
        assert key not in body


def test_finish_route_refuses_garbage(client):
    r = client.post("/api/settings/email-oauth/finish", json={"pasted": "hello world"})
    assert r.status_code == 400
    assert r.json()["detail"]["kind"] == "paste"


def test_cancel_route_drops_the_pending_sign_in(client):
    r = client.post(
        "/api/settings/email-oauth/start",
        json={
            "provider": "google",
            "client_id": GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_SECRET,
        },
    )
    assert r.status_code == 200
    r = client.post("/api/settings/email-oauth/cancel")
    assert r.status_code == 200
    assert r.json() == {"ok": True}
    got = client.get("/api/settings/email-oauth/status").json()
    assert got["pending"] == ""


def test_put_cannot_write_the_sign_in_settings(client, db_session):
    r = client.put(
        "/api/settings",
        json={
            "email_oauth_refresh_token": secrets.token_urlsafe(16),
            "email_auth": "google",
        },
    )
    assert r.status_code == 200
    db_session.expire_all()
    assert not get_setting_raw(db_session, "email_oauth_refresh_token")
    assert not get_setting_raw(db_session, "email_auth")

    r = client.put("/api/settings", json={"email_auth": "password"})
    assert r.status_code == 200
    db_session.expire_all()
    assert get_setting_raw(db_session, "email_auth") == "password"


def test_put_cannot_write_the_client_secret(client, db_session):
    r = client.put(
        "/api/settings",
        json={"email_oauth_client_secret": secrets.token_urlsafe(24)},
    )
    assert r.status_code == 200
    db_session.expire_all()
    assert not get_setting_raw(db_session, "email_oauth_client_secret")


def test_put_cannot_write_the_tenant_or_the_client_id(client, db_session):
    set_setting(db_session, email_oauth.K_TENANT, "organizations")
    set_setting(db_session, email_oauth.K_CLIENT_ID, GOOGLE_CLIENT_ID)
    db_session.commit()
    r = client.put(
        "/api/settings",
        json={"email_oauth_tenant": "evil/../x", "email_oauth_client_id": "x"},
    )
    assert r.status_code == 200
    db_session.expire_all()
    assert get_setting_raw(db_session, email_oauth.K_TENANT) == "organizations"
    assert get_setting_raw(db_session, email_oauth.K_CLIENT_ID) == GOOGLE_CLIENT_ID


def test_get_settings_shows_the_refresh_token_as_a_placeholder(client, db_session):
    set_setting(db_session, "email_oauth_refresh_token", REFRESH_TOKEN)
    db_session.commit()
    got = client.get("/api/settings").json()
    assert got["email_oauth_refresh_token"] == SECRET_PLACEHOLDER


# -- the audit log, the method on a Save, and the status -----------------------------


def audit_rows(db):
    from app.models.audit import AuditLog

    db.flush()
    return db.query(AuditLog).order_by(AuditLog.id).all()


def test_a_routine_refresh_writes_no_audit_row(db_session):
    connect_settings(db_session)
    set_setting(db_session, email_oauth.K_REFRESHED, "1")
    db_session.commit()
    before = len(audit_rows(db_session))

    def handler(request):
        return httpx.Response(
            200,
            json={
                "access_token": ACCESS_TOKEN,
                "refresh_token": REFRESH_TOKEN_2,
                "expires_in": 3600,
            },
        )

    email_oauth.access_token(db_session, client=mock_client(handler))
    assert len(audit_rows(db_session)) == before
    # the rotated token and the time are still saved, the token encrypted
    db_session.expire_all()
    assert get_setting_raw(db_session, email_oauth.K_REFRESH) == REFRESH_TOKEN_2
    assert get_setting_raw(db_session, email_oauth.K_REFRESHED) != "1"
    row = (
        db_session.query(Settings).filter(Settings.key == email_oauth.K_REFRESH).first()
    )
    assert row.value and REFRESH_TOKEN_2 not in row.value


def test_connect_and_disconnect_are_in_the_audit_log(db_session):
    before = len(audit_rows(db_session))
    email_oauth._connected(
        db_session, "google", token_answer(), time.time, "", {"client_id": ""}
    )
    after_connect = audit_rows(db_session)
    assert len(after_connect) > before
    email_oauth.disconnect(
        db_session, client=mock_client(lambda r: httpx.Response(200, json={}))
    )
    assert len(audit_rows(db_session)) > len(after_connect)
    dumped = json.dumps([r.new_values for r in audit_rows(db_session)])
    assert REFRESH_TOKEN not in dumped


def test_a_refused_refresh_leaves_one_audit_row_without_the_token(db_session):
    connect_settings(db_session)
    before = len(audit_rows(db_session))

    def handler(request):
        return httpx.Response(400, json={"error": "invalid_grant"})

    with pytest.raises(email_oauth.OAuthError):
        email_oauth.access_token(db_session, client=mock_client(handler))
    rows = audit_rows(db_session)[before:]
    assert len(rows) == 1
    assert rows[0].action == "FAILED"
    assert rows[0].new_values == {"email_sign_in": "Google", "reason": "expired"}
    assert REFRESH_TOKEN not in json.dumps(rows[0].new_values)


def test_a_network_failure_leaves_no_audit_row(db_session):
    connect_settings(db_session)
    before = len(audit_rows(db_session))

    def handler(request):
        raise httpx.ConnectError("cannot reach the server")

    with pytest.raises(email_oauth.OAuthError):
        email_oauth.access_token(db_session, client=mock_client(handler))
    assert len(audit_rows(db_session)) == before


@pytest.mark.parametrize("typed", ["Password", "PASSWORD", " password "])
def test_a_save_takes_the_password_method_in_any_case(client, db_session, typed):
    connect_settings(db_session)
    r = client.put("/api/settings", json={"email_auth": typed})
    assert r.status_code == 200
    db_session.expire_all()
    assert get_setting_raw(db_session, "email_auth") == "password"


def test_a_save_refuses_an_unknown_method(client, db_session):
    connect_settings(db_session)
    r = client.put(
        "/api/settings", json={"email_auth": "carrier-pigeon", "smtp_port": "25"}
    )
    assert r.status_code == 422
    assert "Password, Google or Microsoft" in r.json()["detail"]
    db_session.expire_all()
    assert get_setting_raw(db_session, "email_auth") == "google"
    assert get_setting_raw(db_session, "smtp_port") != "25"


def test_a_save_still_cannot_switch_to_google_in_any_case(client, db_session):
    for typed in ("Google", "MICROSOFT"):
        r = client.put("/api/settings", json={"email_auth": typed})
        assert r.status_code == 200
        db_session.expire_all()
        assert get_setting_raw(db_session, "email_auth") in (None, "", "password")


def test_status_follows_the_method_in_use(client, db_session):
    connect_settings(db_session)
    got = client.get("/api/settings/email-oauth/status").json()
    assert got["connected"] is True
    assert got["signed_in"] is True
    r = client.put("/api/settings", json={"email_auth": "password"})
    assert r.status_code == 200
    got = client.get("/api/settings/email-oauth/status").json()
    assert got["method"] == "password"
    assert got["connected"] is False
    assert got["signed_in"] is True
    assert got["account"] == ACCOUNT
