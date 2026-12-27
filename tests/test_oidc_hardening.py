"""Sign-in through OpenID Connect: what it does when something is wrong, and
what an install without it never notices. The provider is always a fake."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.services import oidc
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
