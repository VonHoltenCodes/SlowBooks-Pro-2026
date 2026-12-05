"""Settings > Backups: Restore from a file (#1312).

An administrator picks a backup file; it is sent to the server, checked,
and kept in the backups folder under a name the list shows for this company
(the time stamp from its own name kept, a " (1)" a download added ignored).
The restore is then the one every listed backup has.
"""

import secrets
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import backup_files, backup_service, company_file, company_keyring
from app.services import migration_floor


def _head():
    return backup_service._migration_script()[1].get_current_head()


def _company_file(path, name, value, *, revision=None, extra_sql=()):
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("CREATE TABLE settings (key TEXT, value TEXT)")
        conn.execute("INSERT INTO settings VALUES ('company_name', ?)", (name,))
        conn.execute(
            "CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)"
        )
        conn.execute("INSERT INTO alembic_version VALUES (?)", (revision or _head(),))
        conn.execute("CREATE TABLE accounts (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT)")
        conn.execute("CREATE TABLE t (v TEXT)")
        conn.execute("INSERT INTO t VALUES (?)", (value,))
        for sql in extra_sql:
            conn.execute(sql)
        conn.commit()
    return Path(path)


def _value(path):
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute("SELECT v FROM t").fetchone()[0]


class _KeepTheTestConnection:
    """A restore disposes the app's engine; the suite's must stay open."""

    def dispose(self):
        pass


@pytest.fixture
def books(tmp_path, monkeypatch, client):
    import app.database as db_module

    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path / "data"))
    live = tmp_path / "companies" / "harbor-light-bakery.db"
    live.parent.mkdir()
    _company_file(live, "Harbor Light Bakery", "here")
    backups = tmp_path / "backups"
    backups.mkdir()
    elsewhere = tmp_path / "Downloads"
    elsewhere.mkdir()
    monkeypatch.setattr(backup_service, "DATABASE_URL", "sqlite:///" + live.as_posix())
    monkeypatch.setattr(backup_service, "BACKUP_DIR", backups)
    monkeypatch.setattr(db_module, "engine", _KeepTheTestConnection())
    r = client.put("/api/settings", json={"company_name": "Harbor Light Bakery"})
    assert r.status_code == 200, r.text
    return SimpleNamespace(live=live, backups=backups, elsewhere=elsewhere)


def _upload(client, path_or_bytes, filename):
    body = (
        path_or_bytes.read_bytes() if isinstance(path_or_bytes, Path) else path_or_bytes
    )
    return client.post(
        "/api/backups/restore/upload",
        params={"filename": filename},
        content=body,
        headers={"Content-Type": "application/octet-stream"},
    )


def _folder(books):
    return sorted(p.name for p in books.backups.iterdir())


def test_a_downloaded_backup_lands_in_the_list_and_restores(client, books):
    made = _company_file(
        books.elsewhere / "harbor-light-bakery_20261201_101500 (1).db",
        "Harbor Light Bakery",
        "from the other computer",
    )
    r = _upload(client, made, made.name)
    assert r.status_code == 200, r.text
    name = r.json()["filename"]
    assert r.json()["checked"] is True
    # this company's name, the stamp from the file's own name
    assert name == "harbor-light-bakery_20261201_101500.db"
    listed = [b["filename"] for b in client.get("/api/backups").json()]
    assert name in listed

    r = client.post("/api/backups/restore", json={"filename": name})
    assert r.status_code == 200, r.text
    assert r.json()["safety_backup"].startswith("harbor-light-bakery_")
    assert _value(books.live) == "from the other computer"


def test_a_name_with_no_stamp_takes_the_time_now_and_never_overwrites(client, books):
    made = _company_file(books.elsewhere / "books.db", "Harbor Light Bakery", "one")
    first = _upload(client, made, "My books (2).db").json()["filename"]
    assert backup_service.parse_backup_name(first)["slug"] == "harbor-light-bakery"
    again = _upload(client, made, first)
    assert again.status_code == 200
    second = again.json()["filename"]
    assert second != first and second.startswith(first[: -len(".db")])
    assert {first, second} <= {b["filename"] for b in client.get("/api/backups").json()}


def test_another_companys_backup_still_asks_a_second_time(client, books):
    made = _company_file(books.elsewhere / "x.db", "Riverbend Farm", "theirs")
    name = _upload(client, made, "riverbend-farm_20261201_101500.db").json()["filename"]
    assert name.startswith("harbor-light-bakery_")
    r = client.post("/api/backups/restore", json={"filename": name})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "other_company"
    assert _value(books.live) == "here"


@pytest.mark.parametrize(
    "body",
    [b"%PDF-1.7\n" + b"x" * 5000, b"", secrets.token_bytes(3000)],
    ids=["pdf", "empty", "noise"],
)
def test_a_file_that_is_not_a_backup_is_refused_and_not_kept(client, books, body):
    r = _upload(client, body, "harbor-light-bakery_20261201_101500.db")
    assert r.status_code == 400
    assert r.json()["detail"]["message"] == backup_files.NOT_A_BACKUP_MESSAGE
    assert _folder(books) == []


def test_a_sqlite_file_that_is_not_a_company_is_refused(client, books):
    other = books.elsewhere / "photos.db"
    with closing(sqlite3.connect(other)) as conn:
        conn.execute("CREATE TABLE photos (id INTEGER PRIMARY KEY)")
        conn.commit()
    r = _upload(client, other, other.name)
    assert r.status_code == 400
    assert _folder(books) == []


def test_newer_and_too_old_backups_are_refused_with_the_restores_sentences(
    client, books
):
    newer = _company_file(
        books.elsewhere / "n.db", "Harbor Light Bakery", "x", revision="ffffffffffff"
    )
    r = _upload(client, newer, newer.name)
    assert r.status_code == 409
    assert r.json()["detail"]["message"] == backup_service.NEWER_BACKUP_MESSAGE
    floor = migration_floor._at_or_past_floor()
    old_rev = next(r for r in migration_floor._known() if r not in floor)
    old = _company_file(
        books.elsewhere / "o.db", "Harbor Light Bakery", "x", revision=old_rev
    )
    r = _upload(client, old, old.name)
    assert r.status_code == 409
    assert r.json()["detail"]["message"] == migration_floor.BELOW_FLOOR_MESSAGE
    assert _folder(books) == []


def test_the_size_cap(client, books, monkeypatch):
    made = _company_file(books.elsewhere / "b.db", "Harbor Light Bakery", "x")
    monkeypatch.setattr(backup_files, "BACKUP_FILE_MAX_BYTES", 2048)
    r = _upload(client, made, made.name)
    assert r.status_code == 413
    assert _folder(books) == []


def test_only_an_administrator(client, books, db_session):
    from app.models.users import ROLE_BOOKKEEPER, User
    from app.services import auth as auth_service

    password = secrets.token_urlsafe(16)
    db_session.add(
        User(
            username="keeper",
            display_name="Keeper",
            password_hash=auth_service.hash_password(password),
            role=ROLE_BOOKKEEPER,
            is_active=True,
        )
    )
    db_session.commit()
    made = _company_file(books.elsewhere / "b.db", "Harbor Light Bakery", "x")
    client.post("/api/auth/logout")
    r = client.post(
        "/api/auth/login", json={"username": "keeper", "password": password}
    )
    assert r.status_code == 200, r.text
    r = _upload(client, made, made.name)
    assert r.status_code == 403
    assert _folder(books) == []


def test_an_api_token_is_refused(client, books, legacy_admin_token):
    made = _company_file(books.elsewhere / "b.db", "Harbor Light Bakery", "x")
    r = client.post(
        "/api/tokens",
        json={"label": "keeper-backups", "role": "bookkeeper", "allow_backups": True},
    )
    assert r.status_code == 201, r.text
    for secret in (r.json()["token"], legacy_admin_token()):
        api = TestClient(app)
        api.headers["Authorization"] = f"Bearer {secret}"
        r = _upload(api, made, made.name)
        assert r.status_code == 403, r.text
    assert _folder(books) == []


def test_restore_refuses_a_file_with_a_trigger(client, books):
    """A file dropped into the backups folder by hand is checked too."""
    odd = books.backups / "harbor-light-bakery_20261201_101500.db"
    _company_file(
        odd,
        "Harbor Light Bakery",
        "odd",
        extra_sql=("CREATE TRIGGER t AFTER INSERT ON t BEGIN DELETE FROM t; END",),
    )
    r = client.post("/api/backups/restore", json={"filename": odd.name})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "not_a_backup"
    assert _value(books.live) == "here"


def test_the_upload_is_checked_before_it_is_opened(client, books, monkeypatch):
    """Nothing opens the sent file as a database before its first bytes are
    checked, and every open is read-only."""
    from app.services import company_file

    opened = []
    real = company_file.connect_raw

    def _spy(path, key=None, *, readonly=False):
        opened.append(readonly)
        return real(path, key, readonly=readonly)

    monkeypatch.setattr(company_file, "connect_raw", _spy)
    r = _upload(client, b"MZ" + secrets.token_bytes(5000), "x.db")
    assert r.status_code == 400
    assert opened == []
    made = _company_file(books.elsewhere / "b.db", "Harbor Light Bakery", "x")
    assert _upload(client, made, made.name).status_code == 200
    assert opened and all(opened)


@pytest.mark.skipif(not company_file.available(), reason="no SQLCipher here")
def test_another_companys_encrypted_backup_asks_a_second_time_once_its_key_is_in(
    client, books
):
    """An encrypted backup made under another key names its company only
    when its recovery key is given; the upload renamed it for this company,
    so the stored name is what says whose it is."""
    recovery = company_keyring.new_recovery_key()
    made = _company_file(books.elsewhere / "x.db", "Riverbend Farm", "theirs")
    company_file.convert(
        made, company_keyring.key_from_recovery(recovery), encrypt=True
    )
    r = _upload(client, made, "riverbend-farm_20261201_101500.db")
    assert r.status_code == 200, r.text
    assert r.json()["checked"] is False
    name = r.json()["filename"]
    assert name.startswith("harbor-light-bakery_")

    r = client.post("/api/backups/restore", json={"filename": name})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "other_key"
    body = {"filename": name, "recovery_key": recovery}
    r = client.post("/api/backups/restore", json=body)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "other_company"
    assert r.json()["detail"]["backup_company"] == "Riverbend Farm"
    assert _value(books.live) == "here"


@pytest.mark.skipif(not company_file.available(), reason="no SQLCipher here")
def test_a_file_that_only_looks_encrypted_is_kept_unchecked_and_never_restored(
    client, books
):
    """Random bytes in whole pages cannot be told from an encrypted backup
    without its key: the answer says the file was not checked, and the
    restore refuses it at the recovery key."""
    r = _upload(client, secrets.token_bytes(8192), "archive.tar")
    assert r.status_code == 200, r.text
    assert r.json()["checked"] is False
    name = r.json()["filename"]
    r = client.post("/api/backups/restore", json={"filename": name})
    assert r.json()["detail"]["code"] == "other_key"
    body = {"filename": name, "recovery_key": company_keyring.new_recovery_key()}
    r = client.post("/api/backups/restore", json=body)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "wrong_recovery_key"
    assert _value(books.live) == "here"
