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
