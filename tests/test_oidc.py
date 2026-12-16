import pytest
from app.services import oidc


@pytest.fixture
def configured(monkeypatch):
    for key, value in dict(
        ENABLED="true",
        ISSUER="https://id.example",
        CLIENT_ID="books",
        CLIENT_SECRET="dummy-value",
        REDIRECT_URI="https://books.example/api/auth/oidc/callback",
        GROUP_ROLE_MAP='{"staff":"bookkeeper"}',
    ).items():
        monkeypatch.setenv("OIDC_" + key, value)
    monkeypatch.delenv("OIDC_SESSION_MAX_AGE_SECONDS", raising=False)


def test_settings(configured, monkeypatch):
    assert oidc.settings().lifetime == 3600
    assert "dummy-value" not in repr(oidc.settings())
    monkeypatch.setenv("OIDC_SESSION_MAX_AGE_SECONDS", "900")
    assert oidc.settings().lifetime == 900
    monkeypatch.delenv("OIDC_ENABLED")
    assert oidc.settings() is None
