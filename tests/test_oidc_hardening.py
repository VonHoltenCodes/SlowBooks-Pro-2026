"""Sign-in through OpenID Connect: what it does when something is wrong, and
what an install without it never notices. The provider is always a fake."""

import base64
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app.services import oidc, oidc_client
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
