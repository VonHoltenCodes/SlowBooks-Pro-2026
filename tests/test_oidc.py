import secrets

import pytest
from app.services import oidc

# made for this run: no literal secret in the repo, not even a pretend one
SECRET = secrets.token_urlsafe(24)
VERIFIER = secrets.token_urlsafe(48)
NONCE = secrets.token_urlsafe(24)
STATE = secrets.token_urlsafe(24)
CODE = secrets.token_urlsafe(24)
ACCESS_TOKEN = secrets.token_urlsafe(24)
ID_TOKEN = secrets.token_urlsafe(24)


@pytest.fixture
def configured(monkeypatch):
    from app.services import oidc_client

    oidc_client.forget()  # nothing kept from another test's provider
    for key, value in dict(
        ENABLED="true",
        ISSUER="https://id.example",
        CLIENT_ID="books",
        CLIENT_SECRET=SECRET,
        REDIRECT_URI="https://books.example/api/auth/oidc/callback",
        GROUP_ROLE_MAP='{"staff":"bookkeeper"}',
    ).items():
        monkeypatch.setenv("OIDC_" + key, value)
    monkeypatch.delenv("OIDC_SESSION_MAX_AGE_SECONDS", raising=False)


def test_settings(configured, monkeypatch):
    assert oidc.settings().lifetime == 3600
    assert SECRET not in repr(oidc.settings())
    monkeypatch.setenv("OIDC_SESSION_MAX_AGE_SECONDS", "900")
    assert oidc.settings().lifetime == 900
    monkeypatch.delenv("OIDC_ENABLED")
    assert oidc.settings() is None


@pytest.mark.parametrize(
    "key,value",
    [
        ("ISSUER", "http://id"),
        ("SESSION_MAX_AGE_SECONDS", "0"),
        ("SCOPES", "profile"),
        ("CLIENT_SECRET", ""),
    ],
)
def test_bad_config(configured, monkeypatch, key, value):
    monkeypatch.setenv("OIDC_" + key, value)
    with pytest.raises(ValueError):
        oidc.settings()


def test_server(configured):
    oidc.validate_server(True, False)
    for args in [(False, False), (True, True)]:
        with pytest.raises(ValueError):
            oidc.validate_server(*args)


@pytest.mark.parametrize(
    "raw", ["{}", "[]", '{"a":"super"}', '{"a":"admin","a":"readonly"}']
)
def test_invalid_mapping(raw):
    with pytest.raises(ValueError):
        oidc.parse_mapping(raw)


@pytest.mark.parametrize(
    "groups,expected",
    [
        (None, None),
        ("staff", None),
        (["staff", 1], None),
        ([], None),
        (["Staff"], None),
        (["staff", "unknown"], "bookkeeper"),
        (["staff", "team"], "bookkeeper"),
        (["staff", "boss"], None),
    ],
)
def test_mapping(configured, groups, expected):
    cfg = oidc.settings()
    cfg.mapping.update(team="bookkeeper", boss="admin")
    assert oidc.mapped_role(cfg, {"groups": groups}) == expected


def test_discovery(configured, monkeypatch):
    from app.services import oidc_client as client

    cfg = oidc.settings()
    meta = dict(
        issuer=cfg.issuer,
        authorization_endpoint="https://id/auth",
        token_endpoint="https://id/token",
        jwks_uri="https://id/keys",
    )
    monkeypatch.setattr(client, "fetch", lambda url: meta)
    assert client.discover(cfg) == meta
    client.forget()
    meta["issuer"] = "other"
    with pytest.raises(ValueError):
        client.discover(cfg)
    meta.update(issuer=cfg.issuer, token_endpoint="http://id")
    with pytest.raises(ValueError):
        client.discover(cfg)


def test_single_use(monkeypatch):
    from app.services import oidc_state as state
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    engine = create_engine("sqlite://")
    state.OIDCLogin.__table__.create(engine)
    with Session(engine) as db:
        state.save(db, "a")
        assert state.consume(db, "a")
        assert not state.consume(db, "a")
        state.save(db, "b")
        monkeypatch.setattr(
            state, "time", type("Clock", (), {"time": lambda: 3000000000})
        )
        assert not state.consume(db, "b")


def test_binding(configured):
    from app.services import oidc_state as state
    from starlette.responses import Response

    response = Response()
    browser = state.bind(response)
    cookie = response.headers["set-cookie"]
    assert all(
        k in cookie for k in ["Secure", "HttpOnly", "SameSite=lax", "Max-Age=300"]
    )
    cfg = oidc.settings()
    proofs = state.proofs(cfg, "state", browser)
    assert len(set(proofs)) == 3
    assert proofs != state.proofs(cfg, "state", "other")
    assert proofs != state.proofs(cfg, "other", browser)


def test_authorize(configured):
    from app.services.oidc_client import authorize
    from urllib.parse import urlsplit, parse_qs

    cfg = oidc.settings()
    url = authorize(
        cfg, dict(authorization_endpoint="https://id/auth"), STATE, NONCE, VERIFIER
    )
    params = parse_qs(urlsplit(url).query)
    assert params["code_challenge_method"] == ["S256"]
    assert params["nonce"] == [NONCE]
    assert params["state"] == [STATE]
    assert params["redirect_uri"] == [cfg.redirect]
    assert cfg.secret not in url and VERIFIER not in url


def test_exchange(configured, monkeypatch):
    from app.services.oidc_client import exchange
    from urllib.parse import parse_qs

    # Authlib uses httpx2 where it is installed, and httpx where it is not
    try:
        import httpx2 as httpx
    except ImportError:
        import httpx

    cfg = oidc.settings()

    def send(self, request, **kwargs):
        assert str(request.url) == "https://id/token"
        body = parse_qs(request.content.decode())
        assert body["code"] == [CODE]
        assert body["code_verifier"] == [VERIFIER]
        assert body["redirect_uri"] == [cfg.redirect]
        return httpx.Response(
            200,
            request=request,
            json={"access_token": ACCESS_TOKEN, "id_token": ID_TOKEN},
        )

    monkeypatch.setattr(httpx.Client, "send", send)
    assert (
        exchange(cfg, dict(token_endpoint="https://id/token"), CODE, VERIFIER)[
            "id_token"
        ]
        == ID_TOKEN
    )


def test_signed_claims(configured, monkeypatch):
    import time
    from joserfc import jwt
    from joserfc.jwk import RSAKey
    from joserfc.errors import JoseError
    from app.services import oidc_client as client

    cfg = oidc.settings()
    key = RSAKey.generate_key()
    monkeypatch.setattr(
        client, "fetch", lambda url: {"keys": [key.as_dict(private=False)]}
    )
    now = int(time.time())

    def verify(signer=key, **changes):
        claims = dict(
            iss=cfg.issuer,
            sub="alice",
            aud=cfg.client_id,
            nonce=NONCE,
            iat=now,
            exp=now + 60,
        )
        claims.update(changes)
        token = jwt.encode({"alg": "RS256"}, claims, signer)
        return client.verify(
            cfg,
            {"jwks_uri": "keys"},
            dict(id_token=token, access_token=ACCESS_TOKEN),
            NONCE,
        )

    assert verify()["sub"] == "alice"
    for changes in [
        dict(iss="bad"),
        dict(aud="bad"),
        dict(exp=now - 60),
        dict(nonce=secrets.token_urlsafe(24)),
        dict(signer=RSAKey.generate_key()),
    ]:
        with pytest.raises(JoseError):
            verify(**changes)


def test_session_rotation(monkeypatch):
    from app.routes import auth
    from types import SimpleNamespace

    for name in [
        "remember_this_start",
        "remember_this_company",
        "_note_sign_in",
        "_working_in_another_company",
    ]:
        monkeypatch.setattr(auth, name, lambda *args: None)
    request = SimpleNamespace(session={"stale": True})
    auth.start_session(
        request,
        SimpleNamespace(
            id=3, username="a", display_name="A", role="readonly", session_version=7
        ),
    )
    assert "stale" not in request.session
    assert request.session["session_version"] == 7
    assert request.session["authenticated"]


def test_absolute_lifetime(configured, monkeypatch):
    from types import SimpleNamespace

    user = SimpleNamespace(oidc_issuer=oidc.settings().issuer)
    session = dict(oidc_started=10, oidc_issuer=user.oidc_issuer, last_activity=3600)
    assert oidc.current_session(session, user, 3609)
    assert not oidc.current_session(session, user, 3610)
    monkeypatch.setenv("OIDC_ISSUER", "https://new")
    assert not oidc.current_session(session, user, 11)
    monkeypatch.delenv("OIDC_ENABLED")
    assert not oidc.current_session(session, user, 11)


@pytest.fixture
def flow(configured, monkeypatch):
    from app.routes import oidc as routes

    monkeypatch.setattr(routes.limiter, "enabled", False)

    monkeypatch.setattr(routes.auth, "password_is_set", lambda db: True)
    monkeypatch.setattr(routes.auth, "restore_under_way", lambda: False)
    monkeypatch.setattr(
        routes.client,
        "discover",
        lambda cfg: dict(authorization_endpoint="https://id/auth"),
    )
    return routes


def test_start(flow, monkeypatch):
    from starlette.requests import Request

    saved = []
    monkeypatch.setattr(flow.state, "save", lambda db, d: saved.append(d))
    request = Request({"type": "http", "headers": [], "session": {}})
    response = flow.login(request=request, db=None)
    assert response.headers["location"].startswith("https://id/auth?")
    assert len(saved) == 1
    monkeypatch.delenv("OIDC_ENABLED")
    with pytest.raises(flow.HTTPException):
        flow.ready(None)


def test_callback(flow, monkeypatch):
    from types import SimpleNamespace
    from app.services import auth

    request = SimpleNamespace(
        query_params=dict(state=STATE, code=CODE),
        cookies={flow.state.COOKIE: secrets.token_urlsafe(48)},
        session={},
    )
    remaining = [True, False]
    attempts = []
    monkeypatch.setattr(
        flow.auth, "_record_login_attempt", lambda db, r, ok: attempts.append(ok)
    )
    monkeypatch.setattr(flow.state, "consume", lambda *a: remaining.pop(0))
    monkeypatch.setattr(flow.client, "exchange", lambda *a: {})
    monkeypatch.setattr(flow.client, "verify", lambda *a: {"sub": "abc"})
    monkeypatch.setattr(auth, "ensure_admin_user", lambda db: None)
    monkeypatch.setattr(flow.oidc_users, "sign_in", lambda *a: object())
    monkeypatch.setattr(
        flow.auth, "start_session", lambda r, u: r.session.update(authenticated=True)
    )
    assert flow.callback(request=request, db=None).status_code == 303
    assert request.session["oidc_issuer"] == oidc.settings().issuer
    replayed = flow.callback(request=request, db=None)
    assert replayed.headers["location"] == "/?sso=failed"
    assert attempts == [True, False]


def test_log_redaction(flow):
    from types import SimpleNamespace

    record = SimpleNamespace(
        args=("local", "GET", "/api/auth/oidc/callback?code=" + CODE, "1.1", 303)
    )
    assert flow.redact_callback(record)
    assert record.args[2] == "/api/auth/oidc/callback"


def test_login_ui():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "app/static/js"
    login = (root / "auth.js").read_text()
    assert 'href="/api/auth/oidc/login"' in login
    assert "escapeText(oidcLabel)" in login
    assert "SSO managed" in (root / "settings.js").read_text()
