"""Deleting a backup from Settings (#1652).

A backup could be made, downloaded and restored, but never removed from
the page; removing one meant finding the file on disk. An administrator
signed in deletes one of this company's backups by name: the file goes,
its record goes, and the audit log says who removed it. Another company's
backup is not listed, so it is not deletable either, and an API token or
another role never deletes one.
"""

import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.backups import Backup
from app.services import backup_service

ROOT = Path(__file__).resolve().parents[1]


class _KeepTheTestConnection:
    """The suite's engine must stay open (see test_backups_per_company)."""

    def dispose(self):
        pass


def _make_books(path, company, value="original"):
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("CREATE TABLE settings (key TEXT, value TEXT)")
        conn.execute("INSERT INTO settings VALUES ('company_name', ?)", (company,))
        conn.execute("CREATE TABLE t (v TEXT)")
        conn.execute("INSERT INTO t VALUES (?)", (value,))
        conn.execute("CREATE TABLE accounts (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT)")
        conn.execute("CREATE TABLE alembic_version (version_num TEXT)")
        conn.execute(
            "INSERT INTO alembic_version VALUES (?)",
            (backup_service._migration_script()[1].get_current_head(),),
        )
        conn.commit()


@pytest.fixture
def books(tmp_path, monkeypatch, client):
    import app.database as db_module

    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path / "data"))
    live = tmp_path / "companies" / "harbor-light-bakery.db"
    live.parent.mkdir()
    _make_books(live, "Harbor Light Bakery")
    backups = tmp_path / "backups"
    backups.mkdir()
    monkeypatch.setattr(backup_service, "DATABASE_URL", "sqlite:///" + live.as_posix())
    monkeypatch.setattr(backup_service, "BACKUP_DIR", backups)
    monkeypatch.setattr(db_module, "engine", _KeepTheTestConnection())
    r = client.put("/api/settings", json={"company_name": "Harbor Light Bakery"})
    assert r.status_code == 200, r.text
    return SimpleNamespace(live=live, backups=backups)


def _backup(client):
    r = client.post("/api/backups")
    assert r.status_code == 200, r.text
    return r.json()["filename"]


def _listed(client):
    r = client.get("/api/backups")
    assert r.status_code == 200, r.text
    return {b["filename"] for b in r.json()}


def _token(client, label, role="bookkeeper", **extra):
    r = client.post("/api/tokens", json={"label": label, "role": role, **extra})
    assert r.status_code == 201, r.text
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return c


def test_an_administrator_deletes_one_of_this_companys_backups(
    books, client, db_session
):
    name = _backup(client)
    path = books.backups / name
    assert path.exists() and name in _listed(client)

    r = client.delete(f"/api/backups/{name}")
    assert r.status_code == 200, r.text
    assert r.json()["filename"] == name

    assert not path.exists()
    assert name not in _listed(client)
    assert db_session.query(Backup).filter(Backup.filename == name).first() is None
    rows = (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "backups", AuditLog.action == "DELETE")
        .all()
    )
    assert any((row.old_values or {}).get("filename") == name for row in rows)


def test_another_companys_backup_is_neither_listed_nor_deleted(books, client):
    _make_books(books.backups / "riverbend-books_20260901_120000.db", "Riverbend Books")
    other = books.backups / "riverbend-books_20260901_120000.db"

    r = client.delete("/api/backups/riverbend-books_20260901_120000.db")
    assert r.status_code == 404, r.text
    assert other.exists()


def test_a_bad_backup_name_is_refused(books, client):
    r = client.delete("/api/backups/not-a-backup.txt")
    assert r.status_code == 400, r.text


def test_no_api_token_deletes_a_backup_whatever_it_was_allowed(books, client):
    name = _backup(client)
    path = books.backups / name
    for role in ("bookkeeper", "accountant", "readonly"):
        allowed = _token(client, f"allowed-{role}", role, allow_backups=True)
        r = allowed.delete(f"/api/backups/{name}")
        assert r.status_code == 403, (role, r.status_code, r.text)
    assert path.exists() and name in _listed(client)


def test_settings_offers_delete_beside_download_and_restore():
    js = (ROOT / "app" / "static" / "js" / "settings.js").read_text(encoding="utf-8")
    listing = js[js.index("async loadBackups() {") : js.index("_when(iso) {")]
    assert "SettingsPage.deleteBackup(this.dataset.filename)" in listing
    assert ">Delete</button>" in listing
    delete = js[js.index("async deleteBackup(filename) {") :]
    assert "API.del(`/backups/${encodeURIComponent(filename)}`)" in delete
    assert "askConfirm(" in delete.split("API.del", 1)[0]
