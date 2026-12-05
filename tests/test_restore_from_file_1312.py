"""Settings > Backups: Restore from a file (#1312).

An administrator picks a backup file; it is sent to the server, checked,
and kept in the backups folder under a name the list shows for this company
(the time stamp from its own name kept, a " (1)" a download added ignored).
The restore is then the one every listed backup has.
"""

import json
import secrets
import shutil
import sqlite3
import subprocess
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


def _listed(client, name):
    return {b["filename"]: b for b in client.get("/api/backups").json()}[name]


def test_the_list_gives_the_clock_time_in_its_name_never_a_moment(client, books):
    """NEW-283: a backup made at 10:38 PM and brought in later is listed
    with the clock time its name carries, as written: the time zone of the
    computer that made it is not known, so it is not turned into a moment
    (read as this computer's time it could be later than the truth), and
    never dated by when the file arrived."""
    made = _company_file(
        books.elsewhere / "my-company_20261204_223852 (1).db",
        "Harbor Light Bakery",
        "made on the other computer",
    )
    r = _upload(client, made, made.name)
    assert r.status_code == 200, r.text
    listed = _listed(client, r.json()["filename"])
    assert listed["created_at"] is None
    assert listed["name_clock_time"] == "2026-12-04T22:38:52"


def test_a_file_with_no_stamp_in_its_name_is_not_dated_by_its_arrival(client, books):
    made = _company_file(books.elsewhere / "books.db", "Harbor Light Bakery", "one")
    name = _upload(client, made, "My books.db").json()["filename"]
    assert backup_service.parse_backup_name(name)["tag"] == backup_files.ARRIVED_TAG
    assert _listed(client, name)["created_at"] is None
    assert _listed(client, name)["name_clock_time"] is None
    # downloaded and brought in again, it is still not dated
    again = _upload(client, made, name).json()["filename"]
    assert again != name
    assert _listed(client, again)["created_at"] is None
    assert _listed(client, again)["name_clock_time"] is None


def test_a_backup_made_here_keeps_its_recorded_moment(client, books):
    """A backup with a record in these books is dated by the record."""
    r = client.post("/api/backups")
    assert r.status_code == 200, r.text
    listed = _listed(client, r.json()["filename"])
    assert listed["created_at"] and listed["name_clock_time"] is None


_CONFIRM_PROBE = r"""
const fs = require('fs'), vm = require('vm');
let modal = '';
const ctx = {
  console, JSON, Promise, setTimeout, clearTimeout,
  location: { hash: '#/settings' },
  history: { pushState() {}, replaceState() {} },
  document: { title: '', addEventListener() {}, getElementById: () => null,
              querySelectorAll: () => [] },
  $: () => null, $$: () => [],
  escapeHtml: (s) => String(s ?? ''),
  toast: () => {}, openModal: (_t, html) => { modal = html; }, closeModal: () => {},
  T: (s) => s,
  Terms: { init() {}, text: (s) => s, isNonprofit: () => false,
           isConstruction: () => false },
  formatDate: (d) => d,
  API: { get: async () => ({ company_name: 'Harbor Light Bakery' }) },
};
ctx.window = {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('app/static/js/app.js', 'utf8') + '\nthis.App = App;', ctx);
vm.runInContext(fs.readFileSync('app/static/js/hint.js', 'utf8'), ctx);
vm.runInContext(fs.readFileSync('app/static/js/settings.js', 'utf8')
  + '\nthis.SettingsPage = SettingsPage;', ctx);
const S = ctx.SettingsPage;
S._backups = [
  { filename: 'dated.db', created_at: '2026-12-05T04:38:52+00:00' },
  { filename: 'named.db', created_at: null, name_clock_time: '2026-12-04T22:38:52' },
  { filename: 'undated.db', created_at: null, name_clock_time: null },
];
(async () => {
  const out = {};
  for (const f of ['dated.db', 'named.db', 'undated.db']) {
    await S.confirmRestore(f);
    out[f] = modal.replace(/\s+/g, ' ');
  }
  console.log(JSON.stringify(out));
})();
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_confirmation_never_names_a_time_it_does_not_know():
    root = Path(__file__).resolve().parents[1]
    out = subprocess.run(
        ["node", "-e", _CONFIRM_PROBE],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    seen = json.loads(out.stdout.strip().splitlines()[-1])
    assert "I understand that everything since Dec" in seen["dated.db"]
    # the clock time in its name, as written and said to be that computer's
    # clock; the tick names no time (NEW-283)
    named = seen["named.db"]
    assert "its name says Dec 4, 2026" in named
    assert "10:38" in named and "PM" in named
    assert "by the clock of the computer that made it" in named
    assert "I understand that everything since this backup was made" in named
    assert "since Dec" not in named
    undated = seen["undated.db"]
    assert "(when it was made is not known)" in undated
    assert "I understand that everything since this backup was made" in undated
    assert "2026" not in undated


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


def _encrypted(path, recovery, *sql):
    """A file encrypted under the key the recovery key derives, holding only
    what ``sql`` makes."""
    with closing(sqlite3.connect(path)) as conn:
        for statement in sql:
            conn.execute(statement)
        conn.commit()
    company_file.convert(
        path, company_keyring.key_from_recovery(recovery), encrypt=True
    )
    return Path(path)


@pytest.mark.skipif(not company_file.available(), reason="no SQLCipher here")
@pytest.mark.parametrize(
    "sql",
    [
        # only a settings table, which is all the restore used to look for
        (
            "CREATE TABLE settings (key TEXT, value TEXT)",
            "INSERT INTO settings VALUES ('company_name', 'Harbor Light Bakery')",
        ),
        # every table a company file has but users and accounts
        (
            "CREATE TABLE settings (key TEXT, value TEXT)",
            "CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)",
            "INSERT INTO alembic_version VALUES ('{head}')",
        ),
    ],
)
def test_an_encrypted_upload_gets_every_check_once_its_key_is_in(client, books, sql):
    """An encrypted file kept unchecked is checked as fully as any other
    chosen file once the recovery key is given, and never copied over the
    books when it is not a company file."""
    recovery = company_keyring.new_recovery_key()
    made = _encrypted(
        books.elsewhere / "x.db", recovery, *(s.format(head=_head()) for s in sql)
    )
    r = _upload(client, made, "harbor-light-bakery_20261201_101500.db")
    assert r.status_code == 200, r.text
    assert r.json()["checked"] is False
    body = {"filename": r.json()["filename"], "recovery_key": recovery}
    r = client.post("/api/backups/restore", json=body)
    assert r.status_code == 400, r.text
    assert r.json()["detail"]["code"] == "not_a_backup"
    r = client.post("/api/backups/restore", json={**body, "allow_other_company": True})
    assert r.status_code == 400
    assert _value(books.live) == "here"


@pytest.mark.skipif(not company_file.available(), reason="no SQLCipher here")
def test_an_encrypted_upload_from_a_newer_version_is_refused_once_its_key_is_in(
    client, books
):
    recovery = company_keyring.new_recovery_key()
    made = _company_file(
        books.elsewhere / "x.db", "Harbor Light Bakery", "x", revision="ffffffffffff"
    )
    company_file.convert(
        made, company_keyring.key_from_recovery(recovery), encrypt=True
    )
    name = _upload(client, made, made.name).json()["filename"]
    body = {"filename": name, "recovery_key": recovery}
    r = client.post("/api/backups/restore", json=body)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "newer_version"
    assert _value(books.live) == "here"


def test_a_settings_view_is_never_read(books):
    """What a backup says about itself is read from tables only: a view
    could run for as long as it likes."""
    odd = books.backups / "harbor-light-bakery_20261201_101500.db"
    with closing(sqlite3.connect(odd)) as conn:
        conn.execute("CREATE TABLE alembic_version (version_num TEXT)")
        conn.execute(
            "CREATE VIEW settings AS SELECT 'company_name' AS key, 'x' AS value"
        )
        conn.commit()
    assert backup_service.read_backup_facts(odd.name) == {}


@pytest.mark.skipif(not hasattr(__import__("os"), "getuid"), reason="POSIX modes")
def test_the_file_being_sent_is_readable_by_this_account_only(
    client, books, monkeypatch
):
    import os
    import stat

    from app.routes import backups as route

    seen = []
    real = route._keep_upload

    def _spy(staged, filename):
        seen.append(stat.S_IMODE(os.stat(staged).st_mode))
        return real(staged, filename)

    monkeypatch.setattr(route, "_keep_upload", _spy)
    old = os.umask(0)
    try:
        made = _company_file(books.elsewhere / "b.db", "Harbor Light Bakery", "x")
        assert _upload(client, made, made.name).status_code == 200
    finally:
        os.umask(old)
    assert seen == [0o600]


def test_an_upload_never_replaces_a_backup_made_a_moment_before(
    client, books, monkeypatch
):
    """The name is checked free and then taken: a backup that appears in
    between keeps its place, and the upload takes the next name."""
    taken = books.backups / "harbor-light-bakery_20261201_101500.db"
    _company_file(taken, "Harbor Light Bakery", "made a moment before")
    real = backup_files.restore_name
    calls = []

    def _racing(original, slug, folder):
        calls.append(original)
        if len(calls) == 1:
            return taken.name  # was free when looked at
        return real(original, slug, folder)

    monkeypatch.setattr(backup_files, "restore_name", _racing)
    made = _company_file(books.elsewhere / "b.db", "Harbor Light Bakery", "sent")
    r = _upload(client, made, taken.name)
    assert r.status_code == 200, r.text
    assert r.json()["filename"] != taken.name
    assert _value(taken) == "made a moment before"
    assert _value(books.backups / r.json()["filename"]) == "sent"


def test_a_windows_network_path_opens_read_only():
    """SQLite refuses a URI that names a host: a backups folder on a
    network share is written with an empty authority."""
    from pathlib import PureWindowsPath

    uri = company_file.readonly_uri(PureWindowsPath(r"\\server\share\b.db"))
    assert uri == "file:////server/share/b.db?mode=ro&immutable=1"
    local = company_file.readonly_uri(PureWindowsPath(r"C:\Books\b.db"))
    assert local == "file:///C:/Books/b.db?mode=ro&immutable=1"
