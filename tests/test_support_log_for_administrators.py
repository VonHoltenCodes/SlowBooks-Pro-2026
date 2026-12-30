"""The support request's log tail is the whole server's log: on an install
with several users it holds other people's request paths and search words.
An administrator signed in themselves reads it; every other role, and every
API token, gets the environment block and a note saying who can send the
log."""

import pytest

import app.routes.support as support_routes
from app.models.users import User
from app.services import auth as auth_service
from tests import made_up

LINE = "2026-12-30 09:15:01 INFO GET /api/search?q=someone-else\n"


@pytest.fixture(name="people")
def people_fixture(client, db_session, tmp_path, monkeypatch):
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path))
    (tmp_path / "launcher.log").write_text(LINE, encoding="utf-8")
    # tokens are made while the single-user session is still the administrator
    token = client.post(
        "/api/tokens", json={"label": "agent-support", "role": "bookkeeper"}
    )
    assert token.status_code == 201, token.text
    word = made_up.password()
    for role in ("admin", "bookkeeper", "accountant", "readonly"):
        db_session.add(
            User(
                username=role + "-support",
                display_name=role.title(),
                password_hash=auth_service.hash_password(word),
                role=role,
                is_active=True,
            )
        )
    db_session.commit()
    client.post("/api/auth/logout")
    return {
        "word": word,
        "token": {"Authorization": f"Bearer {token.json()['token']}"},
    }


def _sign_in(client, role, word):
    client.post("/api/auth/logout")
    r = client.post(
        "/api/auth/login", json={"username": role + "-support", "password": word}
    )
    assert r.status_code == 200, r.text


def test_an_administrator_signed_in_reads_the_log(client, people):
    _sign_in(client, "admin", people["word"])
    body = client.get("/api/support/diagnostics").json()
    assert body["log_available"] is True
    assert "2026-12-30 09:15:01 INFO" in body["log_tail"]
    assert body["log_note"] == ""


@pytest.mark.parametrize("role", ["bookkeeper", "accountant", "readonly"])
def test_no_other_role_is_given_the_log(client, people, role):
    _sign_in(client, role, people["word"])
    r = client.get("/api/support/diagnostics")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["log_available"] is False
    assert body["log_tail"] == ""
    assert "someone-else" not in r.text
    assert body["log_note"] == support_routes.NOT_FOR_THIS_READER
    # the rest of the request is still there to send
    assert "Version: v" in body["environment"]


def test_an_api_token_is_never_given_the_log(client, people):
    r = client.get("/api/support/diagnostics", headers=people["token"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["log_available"] is False and body["log_tail"] == ""
    assert "someone-else" not in r.text


# --- Reveal log file follows the same rule (#1942) -------------------------


@pytest.fixture(name="opened")
def opened_fixture(monkeypatch):
    """The installed app, with the file manager's calls kept, not made."""
    monkeypatch.setenv("SLOWBOOKS_DESKTOP", "1")
    monkeypatch.delenv("SLOWBOOKS_SERVER_MODE", raising=False)
    calls = []
    monkeypatch.setattr(
        support_routes.subprocess, "run", lambda *a, **k: calls.append(a)
    )
    return calls


def test_an_administrator_signed_in_opens_the_log_file(client, people, opened):
    _sign_in(client, "admin", people["word"])
    assert client.get("/api/support/diagnostics").json()["can_reveal_log"] is True
    r = client.post("/api/support/reveal-log")
    assert r.status_code == 200 and r.json()["revealed"] is True
    assert opened


@pytest.mark.parametrize("role", ["bookkeeper", "accountant", "readonly"])
def test_no_other_role_opens_the_log_file(client, people, opened, role):
    _sign_in(client, role, people["word"])
    body = client.get("/api/support/diagnostics").json()
    assert body["is_native"] is True and body["can_reveal_log"] is False
    assert client.post("/api/support/reveal-log").status_code == 403
    assert not opened


@pytest.mark.parametrize(
    "kind",
    [
        {"role": "readonly"},
        {"role": "accountant"},
        {"role": "bookkeeper"},
        {"role": "bookkeeper", "allow_payroll": True},
    ],
    ids=["readonly", "accountant", "bookkeeper", "bookkeeper-payroll"],
)
def test_no_api_token_opens_the_log_file(client, opened, kind):
    made = client.post("/api/tokens", json={"label": "reveal", **kind})
    assert made.status_code == 201, made.text
    client.post("/api/auth/logout")
    head = {"Authorization": f"Bearer {made.json()['token']}"}
    body = client.get("/api/support/diagnostics", headers=head).json()
    assert body["is_native"] is True and body["can_reveal_log"] is False
    assert client.post("/api/support/reveal-log", headers=head).status_code == 403
    assert not opened


def test_a_company_with_no_sign_in_opens_the_log_file(client, opened, tmp_path):
    # the single-user session has no role: it reads the log, so it opens it
    assert client.get("/api/support/diagnostics").json()["can_reveal_log"] is True
    assert client.post("/api/support/reveal-log").status_code == 200


def test_a_browser_install_offers_the_file_to_no_one(client, people, monkeypatch):
    monkeypatch.delenv("SLOWBOOKS_DESKTOP", raising=False)
    _sign_in(client, "admin", people["word"])
    assert client.get("/api/support/diagnostics").json()["can_reveal_log"] is False
    assert client.post("/api/support/reveal-log").status_code == 404
