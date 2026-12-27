"""Sign-in through OpenID Connect: what it does when something is wrong, and
what an install without it never notices. The provider is always a fake."""

import base64
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from app.models.api_tokens import ApiToken
from app.models.users import User
from app.services import api_token_service, oidc, oidc_client, oidc_state, oidc_users
from tests.test_oidc import configured  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


# -- the two libraries are needed only by a server with OIDC on ---------------

_START_THE_APP = """
import sys
for name in {blocked!r}:
    sys.modules[name] = None  # every import of it now raises ImportError
from fastapi.testclient import TestClient
from app.services import oidc_client, oidc_users
from app.main import app
with TestClient(app) as client:
    assert client.get("/health").status_code == 200
    assert client.get("/api/auth/oidc/login").status_code == 404
    assert "oidc_label" not in client.get("/api/auth/status").json()
print("started")
"""


def _start_without(blocked, tmp_path, **env):
    base = {k: v for k, v in os.environ.items() if not k.startswith("OIDC_")}
    return subprocess.run(
        [sys.executable, "-c", _START_THE_APP.format(blocked=blocked)],
        cwd=ROOT,
        env={
            **base,
            "DATABASE_URL": f"sqlite:///{tmp_path / 'books.db'}",
            "PYTHONPATH": str(ROOT),
            **env,
        },
        capture_output=True,
        text=True,
        timeout=100,
    )


def test_the_app_starts_without_the_libraries(tmp_path):
    ran = _start_without(["authlib", "joserfc"], tmp_path)
    assert ran.returncode == 0, ran.stderr[-3000:]
    assert ran.stdout.strip().endswith("started")


@pytest.mark.parametrize(
    "blocked, named", [("authlib", "Authlib"), ("joserfc", "joserfc")]
)
def test_startup_names_the_missing_library(
    configured, monkeypatch, blocked, named  # noqa: F811
):
    for name in list(sys.modules):
        if name.partition(".")[0] == blocked:
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, blocked, None)
    with pytest.raises(RuntimeError) as err:
        oidc.validate_server(True, False)
    assert f"the {named} package is missing" in str(err.value)
    assert str(err.value).count(". ") == 0  # one sentence
    monkeypatch.setenv("OIDC_ENABLED", "false")
    oidc.validate_server(True, False)


# -- the ID token: clocks and algorithms ---------------------------------------


class Provider:
    """A fake provider: its keys, the tokens it signs, and what was fetched."""

    KEYS = "https://id.example/keys"

    def __init__(self):
        self.nonce = secrets.token_urlsafe(24)
        self.access_token = secrets.token_urlsafe(24)
        self.fetched = []
        self.keys = [self.new_key()]

    @staticmethod
    def new_key():
        from joserfc.jwk import RSAKey

        return RSAKey.generate_key(parameters={"kid": secrets.token_hex(8)})

    def fetch(self, url):
        self.fetched.append(url)
        assert url == self.KEYS
        return {"keys": [k.as_dict(private=False) for k in self.keys]}

    def claims(self, **changes):
        now = int(time.time())
        return {
            "iss": "https://id.example",
            "sub": "subject-1",
            "aud": "books",
            "nonce": self.nonce,
            "iat": now,
            "exp": now + 300,
            **changes,
        }

    def sign(self, key=None, header=None, **changes):
        from joserfc import jwt

        key = key or self.keys[0]
        header = header or {"alg": "RS256", "kid": key.kid}
        return jwt.encode(
            header, self.claims(**changes), key, algorithms=[header["alg"]]
        )

    def verify(self, id_token):
        return oidc_client.verify(
            oidc.settings(),
            {"jwks_uri": self.KEYS},
            {"id_token": id_token, "access_token": self.access_token},
            self.nonce,
        )


@pytest.fixture
def provider(configured, monkeypatch):  # noqa: F811
    fake = Provider()
    monkeypatch.setattr(oidc_client, "fetch", fake.fetch)
    return fake


@pytest.mark.parametrize(
    "issued, expires, accepted",
    [
        (0, 300, True),
        (30, 330, True),  # the provider's clock is a little ahead
        (300, 600, False),
        (-300, -30, True),  # ended within the allowance
        (-600, -300, False),
    ],
)
def test_clock_skew(provider, issued, expires, accepted):
    from joserfc.errors import ClaimError

    now = int(time.time())
    token = provider.sign(iat=now + issued, exp=now + expires)
    if accepted:
        assert provider.verify(token)["sub"] == "subject-1"
        return
    with pytest.raises(ClaimError):
        provider.verify(token)


def test_only_the_pinned_algorithms(provider):
    from joserfc.errors import UnsupportedAlgorithmError
    from joserfc.jwk import OctKey

    def part(value):
        raw = json.dumps(value).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    kid = provider.keys[0].kid
    shared = OctKey.import_key(secrets.token_urlsafe(48))
    refused = [
        provider.sign(header={"alg": "RS512", "kid": kid}),
        provider.sign(key=shared, header={"alg": "HS256", "kid": kid}),
        part({"alg": "none", "kid": kid}) + "." + part(provider.claims()) + ".",
    ]
    for token in refused:
        with pytest.raises(UnsupportedAlgorithmError):
            provider.verify(token)


# -- what is kept from the provider, and for how long --------------------------


@pytest.fixture
def clock(monkeypatch):
    from types import SimpleNamespace

    now = [1000.0]
    monkeypatch.setattr(oidc_client, "time", SimpleNamespace(monotonic=lambda: now[0]))
    return now


def test_discovery_is_kept_for_a_while(configured, monkeypatch, clock):  # noqa: F811
    cfg = oidc.settings()
    asked = []

    def fetch(url):
        asked.append(url)
        return {
            "issuer": cfg.issuer,
            "authorization_endpoint": "https://id.example/auth",
            "token_endpoint": "https://id.example/token",
            "jwks_uri": Provider.KEYS,
        }

    monkeypatch.setattr(oidc_client, "fetch", fetch)
    assert oidc_client.discover(cfg) == oidc_client.discover(cfg)
    assert len(asked) == 1
    clock[0] += oidc_client.KEEP_SECONDS + 1
    oidc_client.discover(cfg)
    assert len(asked) == 2


def test_a_refused_discovery_is_not_kept(configured, monkeypatch):  # noqa: F811
    asked = []

    def fetch(url):
        asked.append(url)
        return {"issuer": "https://other.example"}

    monkeypatch.setattr(oidc_client, "fetch", fetch)
    for _ in range(2):
        with pytest.raises(ValueError):
            oidc_client.discover(oidc.settings())
    assert len(asked) == 2


def test_keys_are_kept_until_a_token_names_a_new_one(provider, clock):
    from joserfc.errors import JoseError

    provider.verify(provider.sign())
    provider.verify(provider.sign())
    assert len(provider.fetched) == 1

    # the provider rotates its key: found by asking once more
    provider.keys = [provider.new_key()]
    provider.verify(provider.sign())
    assert len(provider.fetched) == 2

    # a key the provider does not have costs one request and is refused
    with pytest.raises(JoseError):
        provider.verify(provider.sign(key=provider.new_key()))
    assert len(provider.fetched) == 3


def test_a_withdrawn_key_stops_being_accepted(provider, clock):
    from joserfc.errors import JoseError

    old = provider.keys[0]
    provider.verify(provider.sign())
    provider.keys = [provider.new_key()]
    clock[0] += oidc_client.KEEP_SECONDS + 1
    with pytest.raises(JoseError):
        provider.verify(provider.sign(key=old))


def test_a_token_that_names_no_key_gets_fresh_ones(provider):
    provider.verify(provider.sign())
    provider.keys = [provider.new_key()]
    provider.verify(provider.sign(header={"alg": "RS256"}))
    assert len(provider.fetched) == 2


@pytest.fixture
def answers(monkeypatch):
    """httpx itself, with its network replaced by the answer given."""
    import httpx

    def use(respond):
        client = httpx.Client(transport=httpx.MockTransport(respond))
        monkeypatch.setattr(httpx, "stream", client.stream)

    return use


def test_an_answer_has_a_size_limit_and_no_redirect(answers):
    import httpx

    url = "https://id.example/doc"
    answers(lambda request: httpx.Response(200, json={"a": 1}))
    assert oidc_client.fetch(url) == {"a": 1}

    big = b'"' + b"x" * oidc_client.MAX_ANSWER_BYTES + b'"'
    answers(lambda request: httpx.Response(200, content=big))
    with pytest.raises(ValueError, match="too large"):
        oidc_client.fetch(url)

    asked = []

    def elsewhere(request):
        asked.append(str(request.url))
        return httpx.Response(302, headers={"location": "https://other.example/"})

    answers(elsewhere)
    with pytest.raises(httpx.HTTPStatusError):
        oidc_client.fetch(url)
    assert asked == [url]


# -- when the provider takes a role away ---------------------------------------


@pytest.fixture
def mapped(configured, monkeypatch):  # noqa: F811
    monkeypatch.setenv(
        "OIDC_GROUP_ROLE_MAP", json.dumps({"boss": "admin", "staff": "bookkeeper"})
    )


def _person(subject="subject-1", groups=("boss",), **claims):
    return {"sub": subject, "groups": list(groups), **claims}


def _assistant_token(db, maker):
    bearer = api_token_service.generate_token()
    db.add(
        ApiToken(
            label="AI assistant (test)",
            token_hash=api_token_service.hash_token(bearer),
            token_hint=bearer[-4:],
            role="readonly",
            created_by=maker,
        )
    )
    db.commit()
    return bearer


def test_a_refused_administrator_is_one_nowhere(mapped, client, db_session):
    cfg = oidc.settings()
    user = oidc_users.sign_in(db_session, cfg, _person(preferred_username="maple.user"))
    assert user.role == "admin"
    bearer = _assistant_token(db_session, user.username)
    assert api_token_service.resolve(bearer)["role"] == "readonly"

    version = user.session_version
    assert oidc_users.sign_in(db_session, cfg, _person(groups=[])) is None
    db_session.refresh(user)
    assert user.role == "readonly" and user.session_version > version
    assert api_token_service.resolve(bearer).get("maker_gone") is True
    listed = {u["username"]: u["role"] for u in client.get("/api/users").json()}
    assert listed["maple.user"] == "readonly"

    # the next sign-in that succeeds restores what the provider says
    assert oidc_users.sign_in(db_session, cfg, _person()).role == "admin"
    assert api_token_service.resolve(bearer)["role"] == "readonly"


def test_a_role_is_taken_away_from_a_sign_in_turned_off_here(
    mapped, client, db_session
):
    cfg = oidc.settings()
    user = oidc_users.sign_in(db_session, cfg, _person())
    user.is_active = False
    db_session.commit()
    assert oidc_users.sign_in(db_session, cfg, _person(groups=[])) is None
    user.is_active = True
    db_session.commit()
    assert user.role == "readonly"


def test_a_provider_no_longer_in_use_vouches_for_nobody(
    mapped, client, db_session, monkeypatch
):
    user = oidc_users.sign_in(db_session, oidc.settings(), _person())
    bearer = _assistant_token(db_session, user.username)
    monkeypatch.setenv("OIDC_ISSUER", "https://new.example")
    assert api_token_service.resolve(bearer).get("maker_gone") is True
    monkeypatch.setenv("OIDC_ENABLED", "false")
    assert api_token_service.resolve(bearer).get("maker_gone") is True


def test_a_local_administrators_token_does_not_ask_the_provider(client, db_session):
    db_session.add(User(username="oak.user", password_hash="!", role="admin"))
    bearer = _assistant_token(db_session, "oak.user")
    assert api_token_service.resolve(bearer)["role"] == "readonly"


# -- usernames -----------------------------------------------------------------


@pytest.mark.parametrize(
    "asked", ["operator", "System", "ADMIN", "token", "sso-" + "0" * 32]
)
def test_the_apps_own_names_are_not_given_out(mapped, client, db_session, asked):
    user = oidc_users.sign_in(
        db_session, oidc.settings(), _person(preferred_username=asked)
    )
    assert user.username == oidc_users.fallback_username(
        "https://id.example", "subject-1"
    )


def test_two_people_arriving_with_one_name(mapped, client, db_session, monkeypatch):
    cfg = oidc.settings()
    first = oidc_users.sign_in(
        db_session, cfg, _person(preferred_username="maple.user")
    )
    # the second looked the name up before the first one's row was there
    monkeypatch.setattr(oidc_users, "username", lambda *args: "maple.user")
    second = oidc_users.sign_in(
        db_session, cfg, _person("subject-2", preferred_username="maple.user")
    )
    assert first.username == "maple.user"
    assert second.username == oidc_users.fallback_username(cfg.issuer, "subject-2")
    assert second.id != first.id and second.oidc_subject == "subject-2"


def test_a_second_clash_is_an_error_not_a_loop(mapped, client, db_session):
    from sqlalchemy.exc import IntegrityError

    issuer = oidc.settings().issuer
    db_session.add(
        User(
            username=oidc_users.fallback_username(issuer, "subject-1"),
            password_hash="!",
            role="readonly",
        )
    )
    db_session.commit()
    with pytest.raises(IntegrityError):
        oidc_users.sign_in(db_session, oidc.settings(), _person())


# -- a sign-in from the button to the books, and every way it can stop ---------

LOGIN = "/api/auth/oidc/login"
CALLBACK = "/api/auth/oidc/callback"


class Visitor:
    """A signed-out browser: it keeps the cookie that binds the sign-in to
    it, and follows no redirect by itself."""

    def __init__(self, client, provider):
        self.client = client
        self.provider = provider
        self.code = secrets.token_urlsafe(24)
        self.cookie = self.state = None

    def get(self, url, cookie=None, **headers):
        self.client.cookies.clear()
        if cookie:
            headers["cookie"] = cookie
        return self.client.get(url, headers=headers, follow_redirects=False)

    def start(self):
        sent = self.get(LOGIN)
        assert sent.status_code == 303
        asked = parse_qs(urlsplit(sent.headers["location"]).query)
        self.state = asked["state"][0]
        self.provider.nonce = asked["nonce"][0]
        self.cookie = sent.headers["set-cookie"].split(";")[0]
        return self

    def come_back(self, **params):
        params = params or {"code": self.code}
        query = "&".join(f"{k}={v}" for k, v in params.items())
        return self.get(f"{CALLBACK}?state={self.state}&{query}", self.cookie)


@pytest.fixture
def visitor(mapped, provider, client, db_session, monkeypatch):
    monkeypatch.setattr("app.routes.auth.password_is_set", lambda db: True)
    monkeypatch.setattr(
        oidc_client,
        "discover",
        lambda cfg: {
            "authorization_endpoint": "https://id.example/auth",
            "token_endpoint": "https://id.example/token",
            "jwks_uri": provider.KEYS,
        },
    )
    groups = ["boss"]
    monkeypatch.setattr(
        oidc_client,
        "exchange",
        lambda *args: {
            "id_token": provider.sign(groups=groups, name="Maple User"),
            "access_token": provider.access_token,
        },
    )
    visitor = Visitor(client, provider)
    visitor.groups = groups
    return visitor


def _session_cookie(response):
    for cookie in response.headers.get_list("set-cookie"):
        if cookie.startswith("slowbooks_session="):
            return cookie.split(";")[0]
    return None


def _lands_on(response, reason):
    assert response.status_code == 303
    assert response.headers["location"] == "/?sso=" + reason
    assert _session_cookie(response) is None  # whoever was signed in still is


def test_a_sign_in_that_works(visitor):
    back = visitor.start().come_back()
    assert (back.status_code, back.headers["location"]) == (303, "/")
    status = visitor.get("/api/auth/status", _session_cookie(back)).json()
    assert status["user"]["role"] == "admin"


@pytest.mark.parametrize(
    "broken, stage, reason",
    [
        ("discover", "discovery", "unavailable"),
        ("exchange", "token exchange", "failed"),
        ("verify", "ID-token check", "failed"),
    ],
)
def test_a_failure_is_logged_and_lands_on_the_sign_in_screen(
    visitor, monkeypatch, caplog, broken, stage, reason
):
    visitor.start()
    private = secrets.token_urlsafe(24)

    class ProviderTrouble(Exception):
        pass

    def fail(*args):
        raise ProviderTrouble(private)

    monkeypatch.setattr(oidc_client, broken, fail)
    _lands_on(visitor.come_back(), reason)
    said = [r for r in caplog.records if r.name == "app.routes.oidc"]
    assert [(r.levelname, r.getMessage()) for r in said] == [
        ("WARNING", f"Single sign-on stopped at {stage}: ProviderTrouble")
    ]
    for hidden in (private, visitor.code, visitor.state, visitor.provider.nonce):
        assert hidden not in said[0].getMessage()
        assert said[0].exc_info is None


def test_a_provider_that_cannot_be_reached_at_the_start(visitor, monkeypatch, caplog):
    def fail(cfg):
        raise OSError("no route")

    monkeypatch.setattr(oidc_client, "discover", fail)
    _lands_on(visitor.get(LOGIN), "unavailable")
    assert "stopped at discovery: OSError" in caplog.text


def test_other_refusals_land_on_the_sign_in_screen(visitor, monkeypatch):
    # the provider says no
    _lands_on(visitor.start().come_back(error="access_denied"), "failed")
    # a sign-in this browser did not start
    visitor.start()
    visitor.cookie = None
    _lands_on(visitor.come_back(), "failed")
    # a person the provider maps to no role
    visitor.groups[:] = ["elsewhere"]
    _lands_on(visitor.start().come_back(), "denied")
    # a restore under way
    visitor.start()
    monkeypatch.setattr("app.routes.auth.restore_under_way", lambda: True)
    _lands_on(visitor.come_back(), "restoring")
    _lands_on(visitor.get(LOGIN), "restoring")


def test_trouble_with_the_books_is_a_server_error(visitor, monkeypatch, caplog):
    from sqlalchemy.exc import OperationalError

    private = secrets.token_urlsafe(24)

    def fail(*args):
        raise OperationalError("SELECT", {"subject": private}, Exception("gone"))

    visitor.start()
    with monkeypatch.context() as broken:
        broken.setattr(oidc_users, "sign_in", fail)
        answer = visitor.come_back()
    assert answer.status_code == 500
    assert "stopped at user lookup: OperationalError" in caplog.text
    assert private not in caplog.text and private not in answer.text

    # the record of the outstanding sign-in cannot be read
    visitor.start()
    monkeypatch.setattr(oidc_state, "consume", fail)
    with pytest.raises(OperationalError):
        visitor.come_back()


_SCREEN = """
const fs = require("fs"), vm = require("vm");
const box = { textContent: "" }, replaced = [];
const element = () => ({
  id: "", style: {}, children: [], innerHTML: "",
  setAttribute(k, v) { if (k === "id") this.id = v; },
  appendChild() {}, addEventListener() {}, focus() {}, remove() {},
  querySelector: () => element(),
});
const ctx = {
  URLSearchParams,
  escapeHtml: String,
  fetch: async () => ({ ok: true, json: async () => ({}) }),
  window: {
    addEventListener() {},
    location: { pathname: "/", search: process.argv[1], hash: "#/invoices" },
    history: { state: null, replaceState(s, t, url) { replaced.push(url); } },
  },
  document: {
    body: element(), createElement: element, addEventListener() {},
    getElementById: () => null,
    querySelector: (q) => (q.endsWith("#auth-error") ? box : null),
  },
};
vm.createContext(ctx);
for (const f of ["hint.js", "auth.js"])
  vm.runInContext(fs.readFileSync("app/static/js/" + f, "utf8"), ctx);
ctx.window.SlowbooksAuth.promptAuth().then(() =>
  console.log(JSON.stringify({ said: box.textContent, replaced })));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize(
    "search, said, replaced",
    [
        ("?sso=failed", "Single sign-on did not finish.", ["/#/invoices"]),
        ("?sso=unavailable", "The sign-in provider could not be", ["/#/invoices"]),
        ("?sso=denied", "Your account has no access", ["/#/invoices"]),
        ("?sso=restoring", "A backup is being restored.", ["/#/invoices"]),
        ("?sso=Call+this+number", "", ["/#/invoices"]),
        ("?sso=constructor", "", ["/#/invoices"]),
        ("", "", []),
    ],
)
def test_the_sign_in_screen_says_why(search, said, replaced):
    ran = subprocess.run(
        ["node", "-e", _SCREEN, search],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert ran.returncode == 0, ran.stderr
    shown = json.loads(ran.stdout)
    assert shown["replaced"] == replaced
    assert shown["said"].startswith(said) and bool(shown["said"]) == bool(said)


def test_a_browser_already_signed_in_does_not_start_over(visitor, db_session):
    session = _session_cookie(visitor.start().come_back())
    again = visitor.get(LOGIN, session)
    assert (again.status_code, again.headers["location"]) == (303, "/")
    assert oidc_state.COOKIE not in again.headers.get("set-cookie", "")
    assert visitor.get("/api/auth/status", session).json()["authenticated"]

    # a session that has ended is no reason to refuse a new sign-in
    db_session.query(User).filter_by(oidc_subject="subject-1").update(
        {"session_version": User.session_version + 1}
    )
    db_session.commit()
    again = visitor.get(LOGIN, session)
    assert again.headers["location"].startswith("https://id.example/auth?")


@pytest.mark.parametrize(
    "site, starts",
    [
        ("cross-site", False),
        ("same-site", False),
        ("same-origin", True),
        ("none", True),
    ],
)
def test_another_site_cannot_start_a_sign_in(visitor, site, starts):
    sent = visitor.get(LOGIN, **{"Sec-Fetch-Site": site})
    assert sent.status_code == 303
    assert sent.headers["location"].startswith("https://id.example/auth?") is starts
    assert (sent.headers["location"] == "/") is not starts


# -- local administrators ------------------------------------------------------


def _two_admins(client, db_session):
    """The suite's own administrator, and a second one with an end date."""
    from datetime import date, timedelta

    later = (date.today() + timedelta(days=30)).isoformat()
    db_session.query(User).delete()
    db_session.add_all(
        User(username=name, password_hash="!", role="admin")
        for name in ("maple.user", "oak.user")
    )
    db_session.commit()
    first, second = db_session.query(User).order_by(User.id).all()
    ending = client.put(f"/api/users/{second.id}", json={"expires_on": later})
    assert ending.status_code == 200
    return f"/api/users/{first.id}", f"/api/users/{second.id}", later


def test_end_dates_without_oidc_work_as_before(client, db_session):
    first, second, later = _two_admins(client, db_session)
    # the last administrator can be given an end date, and not demoted
    assert client.put(second, json={"is_active": False}).status_code == 200
    assert client.put(first, json={"expires_on": later}).status_code == 200
    assert client.put(first, json={"role": "readonly"}).status_code == 409
    # one with an end date still counts as another administrator
    assert client.put(second, json={"is_active": True}).status_code == 200
    assert client.put(first, json={"role": "readonly"}).status_code == 200


def test_with_oidc_one_administrator_never_ends(
    configured, client, db_session  # noqa: F811
):
    first, second, later = _two_admins(client, db_session)
    assert client.put(first, json={"role": "readonly"}).status_code == 409
    assert client.put(first, json={"expires_on": later}).status_code == 409
    assert client.put(second, json={"role": "readonly"}).status_code == 200


def test_encryption_needs_an_administrator_with_a_password(mapped, client, db_session):
    from types import SimpleNamespace

    from fastapi import HTTPException

    from app.routes import company_file
    from app.services.auth import hash_password

    def ask(user, password):
        request = SimpleNamespace(session={"user_id": user.id})
        return company_file._signed_in_admin(request, db_session, password)

    sso = oidc_users.sign_in(db_session, oidc.settings(), _person())
    for password in (None, secrets.token_urlsafe(16)):
        with pytest.raises(HTTPException) as err:
            ask(sso, password)
        assert err.value.status_code == 403
        assert err.value.detail == company_file.NO_PASSWORD_MESSAGE

    password = secrets.token_urlsafe(16)
    local = User(
        username="oak.user", password_hash=hash_password(password), role="admin"
    )
    db_session.add(local)
    db_session.commit()
    assert ask(local, password) is local
    with pytest.raises(HTTPException) as err:
        ask(local, secrets.token_urlsafe(16))
    assert err.value.detail == company_file.WRONG_PASSWORD_MESSAGE
