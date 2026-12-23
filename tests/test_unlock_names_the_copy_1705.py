"""The unlock screen names a restored copy as the company list does
(#1705): "Lantern Hill Pottery (2)", not its original's name."""

import json
import secrets

import pytest

from app.services import company_service


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(data))
    return data


def test_the_unlock_screens_status_names_a_copy_as_the_list_does(
    unauthed_client, monkeypatch
):
    books = {
        "password": secrets.token_urlsafe(16),
        "company_name": "Lantern Hill Pottery",
    }
    assert unauthed_client.post("/api/auth/setup", json=books).is_success
    unauthed_client.post("/api/auth/logout")
    monkeypatch.setattr(
        company_service, "current_manifest_name", lambda: "Lantern Hill Pottery (2)"
    )
    status = unauthed_client.get("/api/auth/status").json()
    assert status["company_name"] == "Lantern Hill Pottery"
    assert status["company_listed_name"] == "Lantern Hill Pottery (2)"
    # the same name, or no list (a PostgreSQL server): nothing more to say
    for same in ("Lantern Hill Pottery", None):
        monkeypatch.setattr(
            company_service, "current_manifest_name", lambda name=same: name
        )
        assert "company_listed_name" not in (
            unauthed_client.get("/api/auth/status").json()
        )


def test_the_list_keeps_a_copys_own_name(data_dir, monkeypatch):
    """The two names a restored copy has, read as the server reads them."""
    companies = data_dir / "companies"
    companies.mkdir(parents=True)
    for name in ("lantern.db", "lantern-2.db"):
        (companies / name).write_bytes(b"books")
    (data_dir / "companies.json").write_text(
        json.dumps(
            {
                "companies": [
                    {"name": "Lantern Hill Pottery", "file": "lantern.db"},
                    {"name": "Lantern Hill Pottery (2)", "file": "lantern-2.db"},
                ],
                "last_opened": None,
            }
        ),
        encoding="utf-8",
    )
    url = "sqlite:///" + (companies / "lantern-2.db").as_posix()
    monkeypatch.setattr(company_service, "DATABASE_URL", url)
    company_service.sync_manifest_name("Lantern Hill Pottery")
    assert company_service.current_manifest_name() == "Lantern Hill Pottery (2)"
