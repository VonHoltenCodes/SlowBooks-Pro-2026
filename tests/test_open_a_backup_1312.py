"""Open a backup on the first screen (#1312).

A backup could only be restored on the computer that made it. The first
screen now has "Open a backup…": the person picks a backup file, it is
checked, added to the company list as a company of its own under the name
stored in it, brought up to this version and opened at its sign-in screen.
Nothing changes when a check fails.

These call the launcher's bridge (PickerApi) and the service behind it with
a file path; the system's Open dialog and the server start are stand-ins.
"""

import json
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

import desktop_launcher as dl
from app.services import backup_files, backup_service, company_file, company_keyring
from app.services import company_service, migration_floor


def _head():
    return backup_service._migration_script()[1].get_current_head()


def _below_floor_revision():
    floor = migration_floor._at_or_past_floor()
    return next(r for r in migration_floor._known() if r not in floor)


def _company_file(path, name, *, revision=None, users=("owner",), extra_sql=()):
    """A file shaped like a company file: the tables every one has."""
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("CREATE TABLE settings (key TEXT, value TEXT)")
        conn.execute("INSERT INTO settings VALUES ('company_name', ?)", (name,))
        conn.execute(
            "CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)"
        )
        conn.execute("INSERT INTO alembic_version VALUES (?)", (revision or _head(),))
        conn.execute("CREATE TABLE accounts (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute("INSERT INTO accounts (name) VALUES ('Checking')")
        conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT)")
        for u in users:
            conn.execute("INSERT INTO users (username) VALUES (?)", (u,))
        for sql in extra_sql:
            conn.execute(sql)
        conn.commit()
    return Path(path)


def _users(path, key=None):
    with closing(company_file.connect_raw(path, key, readonly=True)) as conn:
        return [r[0] for r in conn.execute("SELECT username FROM users ORDER BY id")]


class _Window:
    """The pywebview window's Open dialog, answering with a chosen path."""

    def __init__(self, path):
        self.path = path
        self.asked = 0

    def create_file_dialog(self, *args, **kwargs):
        self.asked += 1
        return [str(self.path)] if self.path else None


@pytest.fixture
def data(tmp_path, monkeypatch):
    """An empty data folder, no key in hand, and a launch that records what
    it was asked to open instead of starting a server."""
    folder = tmp_path / "data"
    folder.mkdir()
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(folder))
    monkeypatch.delenv(company_file.KEY_ENV, raising=False)
    monkeypatch.delenv(company_file.SECRET_ENV, raising=False)
    monkeypatch.setattr(company_file, "_runtime_key", None)
    launched = []

    def _launch(filename, port, **kwargs):
        launched.append({"file": filename, **kwargs})
        return None

    monkeypatch.setattr(dl, "launch_company", _launch)
    outside = tmp_path / "Somewhere else"
    outside.mkdir()
    return type(
        "Data",
        (),
        {"folder": folder, "launched": launched, "outside": outside},
    )


def _picker(path):
    api = dl.PickerApi(port=0)
    api._window = _Window(path)
    return api


def _listed():
    return [
        (c["name"], c["file"]) for c in company_service._read_manifest()["companies"]
    ]


def _company_dir_files():
    folder = company_service.companies_dir()
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def test_a_backup_from_another_computer_opens_as_a_new_company(data):
    src = _company_file(
        data.outside / "harbor-light-bakery_20261201_101500.db",
        "Harbor Light Bakery",
        users=("owner", "clerk"),
    )
    before = src.read_bytes()
    api = _picker(src)
    out = api.open_backup("")
    assert out["success"] is True, out
    assert out["url"] == "http://127.0.0.1:0"
    assert _listed() == [("Harbor Light Bakery", "harbor-light-bakery.db")]
    opened = company_service.company_db_path("harbor-light-bakery.db")
    # the users in the backup are the company's users
    assert _users(opened) == ["owner", "clerk"]
    # opened at its sign-in screen: the launcher started that file
    assert data.launched[0]["file"] == "harbor-light-bakery.db"
    assert data.launched[0]["key"] is None
    # the chosen file is untouched, and nothing else was left behind
    assert src.read_bytes() == before
    assert _company_dir_files() == ["harbor-light-bakery.db"]
    assert api._window.asked == 1


def test_a_path_with_spaces_and_parentheses(data):
    folder = data.outside / "My Backups (old)"
    folder.mkdir()
    src = _company_file(
        folder / "Harbor Light_20261201_101500 (1).db", "Harbor Light Bakery"
    )
    out = _picker(src).open_backup("")
    assert out["success"] is True, out
    assert _listed() == [("Harbor Light Bakery", "harbor-light-bakery.db")]


@pytest.mark.parametrize(
    "content",
    [
        b"%PDF-1.7\n" + b"x" * 5000,
        b"name,amount\nrent,1200\n",
        b"",
    ],
    ids=["pdf", "csv", "empty"],
)
def test_a_file_that_is_not_a_backup_changes_nothing(data, content):
    src = data.outside / "not a backup.db"
    src.write_bytes(content)
    out = _picker(src).open_backup("")
    assert out["success"] is False
    assert out["error"] == backup_files.NOT_A_BACKUP_MESSAGE
    assert out["needs_key"] is False
    assert _listed() == [] and _company_dir_files() == []
    assert data.launched == []


def test_a_sqlite_file_that_is_not_a_company_changes_nothing(data):
    other = data.outside / "photos.db"
    with closing(sqlite3.connect(other)) as conn:
        conn.execute("CREATE TABLE photos (id INTEGER PRIMARY KEY, path TEXT)")
        conn.commit()
    out = _picker(other).open_backup("")
    assert out["error"] == backup_files.NOT_A_BACKUP_MESSAGE
    assert _listed() == [] and _company_dir_files() == []


def test_a_file_with_a_trigger_is_refused(data):
    src = _company_file(
        data.outside / "odd.db",
        "Odd Books",
        extra_sql=(
            "CREATE TRIGGER t AFTER UPDATE ON alembic_version BEGIN "
            "DELETE FROM accounts; END",
        ),
    )
    out = _picker(src).open_backup("")
    assert out["error"] == backup_files.NOT_A_BACKUP_MESSAGE
    assert _listed() == [] and _company_dir_files() == []


def test_a_backup_from_a_newer_version_is_refused_with_the_restores_sentence(data):
    src = _company_file(
        data.outside / "newer.db", "Harbor Light Bakery", revision="ffffffffffff"
    )
    out = _picker(src).open_backup("")
    assert out["success"] is False
    assert out["error"] == backup_service.NEWER_BACKUP_MESSAGE
    assert out["code"] == "newer_version"
    assert _listed() == [] and _company_dir_files() == []


def test_books_older_than_the_restores_floor_are_refused(data):
    src = _company_file(
        data.outside / "old.db",
        "Harbor Light Bakery",
        revision=_below_floor_revision(),
    )
    out = _picker(src).open_backup("")
    assert out["error"] == migration_floor.BELOW_FLOOR_MESSAGE
    assert _listed() == [] and _company_dir_files() == []


def test_a_folder_or_a_link_is_not_opened(data):
    out = _picker(data.outside).open_backup("")
    assert out["error"] == backup_files.NOT_A_FILE_MESSAGE
    real = _company_file(data.outside / "real.db", "Harbor Light Bakery")
    link = data.outside / "link.db"
    try:
        link.symlink_to(real)
    except (OSError, NotImplementedError):
        pytest.skip("this system makes no symbolic links")
    out = _picker(link).open_backup("")
    assert out["error"] == backup_files.NOT_A_FILE_MESSAGE
    assert _listed() == [] and _company_dir_files() == []


def test_a_file_over_the_size_cap_is_refused(data, monkeypatch):
    src = _company_file(data.outside / "big.db", "Harbor Light Bakery")
    monkeypatch.setattr(backup_files, "BACKUP_FILE_MAX_BYTES", 1024)
    out = _picker(src).open_backup("")
    assert out["code"] == "too_large"
    assert _listed() == [] and _company_dir_files() == []


def test_a_name_already_on_the_list_gets_one_of_its_own(data):
    made = company_service.companies_dir()
    made.mkdir(parents=True)
    existing = _company_file(made / "harbor-light-bakery.db", "Harbor Light Bakery")
    company_service._write_manifest(
        {
            "companies": [
                {"name": "Harbor Light Bakery", "file": "harbor-light-bakery.db"}
            ],
            "last_opened": "harbor-light-bakery.db",
        }
    )
    kept = existing.read_bytes()
    src = _company_file(
        data.outside / "harbor-light-bakery_20261201_101500.db",
        "Harbor Light Bakery",
        users=("someone-else",),
    )
    out = _picker(src).open_backup("")
    assert out["success"] is True, out
    assert _listed() == [
        ("Harbor Light Bakery", "harbor-light-bakery.db"),
        ("Harbor Light Bakery (2)", "harbor-light-bakery-2.db"),
    ]
    # the company that was there is untouched
    assert existing.read_bytes() == kept
    assert _users(made / "harbor-light-bakery-2.db") == ["someone-else"]
    assert data.launched[0]["file"] == "harbor-light-bakery-2.db"


@pytest.mark.skipif(not company_file.available(), reason="no SQLCipher here")
def test_an_encrypted_backup_asks_for_its_recovery_key(data):
    recovery = company_keyring.new_recovery_key()
    key = company_keyring.key_from_recovery(recovery)
    src = _company_file(data.outside / "locked.db", "Harbor Light Bakery")
    company_file.convert(src, key, encrypt=True)
    assert company_file.is_encrypted_file(src)
    api = _picker(src)

    asked = api.open_backup("")
    assert asked["success"] is False and asked["needs_key"] is True
    assert asked["error"] == backup_files.NEEDS_KEY_MESSAGE
    assert _listed() == [] and _company_dir_files() == []

    wrong = api.open_backup(company_keyring.new_recovery_key())
    assert wrong["needs_key"] is True
    assert wrong["error"] == company_keyring.WRONG_RECOVERY_MESSAGE
    assert _listed() == [] and _company_dir_files() == []

    out = api.open_backup(recovery)
    assert out["success"] is True, out
    # the same file throughout: the dialog was shown once
    assert api._window.asked == 1
    opened = company_service.company_db_path("harbor-light-bakery.db")
    # the company stays encrypted under the same key; no plain copy anywhere
    assert company_file.is_encrypted_file(opened)
    assert _users(opened, key) == ["owner"]
    assert _company_dir_files() == [
        "harbor-light-bakery.db",
        "harbor-light-bakery.db.keyring",
    ]
    ring = company_keyring.load(opened)
    assert ring is not None and company_keyring.admins(ring) == []
    # opened with the key, and the sign-in page may set a new administrator
    # password with the recovery key (#719)
    assert data.launched[0]["key"] == key
    assert api._recovery_key == recovery.strip()
    # the bridge never hands the key to the page
    assert "key" not in out and all(not isinstance(v, bytes) for v in out.values())


def test_a_cancelled_dialog_changes_nothing(data):
    api = _picker(None)
    out = api.open_backup("")
    assert out == {"success": False, "cancelled": True}
    assert _listed() == []


# ---------------------------------------------------------------------------
# The chosen file is untrusted input
# ---------------------------------------------------------------------------


def test_nothing_opens_the_chosen_file_as_a_database(data, monkeypatch):
    """The header is checked before any database open; every open is
    read-only, of the copy in the data folder, never the chosen file, and
    nothing is attached."""
    opened = []
    statements = []
    real = company_file.connect_raw

    def _spy(path, key=None, *, readonly=False):
        opened.append((Path(path), readonly))
        conn = real(path, key, readonly=readonly)
        conn.set_trace_callback(statements.append)
        return conn

    monkeypatch.setattr(company_file, "connect_raw", _spy)

    junk = data.outside / "junk.db"
    junk.write_bytes(b"MZ" + secrets.token_bytes(5000))
    assert _picker(junk).open_backup("")["success"] is False
    assert opened == []  # refused on its first bytes alone

    src = _company_file(data.outside / "good.db", "Harbor Light Bakery")
    assert _picker(src).open_backup("")["success"] is True
    assert opened, "the copy was inspected"
    for path, readonly in opened:
        assert readonly is True
        assert path != src
        assert path.parent == company_service.companies_dir()
    assert not any(s.lstrip().upper().startswith("ATTACH") for s in statements)


def test_the_bridge_takes_no_path_from_the_page(data):
    """The page sends a recovery key at most: the file is the one the
    dialog chose."""
    src = _company_file(data.outside / "good.db", "Harbor Light Bakery")
    api = _picker(src)
    out = api.open_backup(json.dumps({"path": "/etc/passwd"}))
    # a recovery key with no file chosen yet shows the dialog first
    assert api._window.asked == 1
    assert out["success"] is True


# ---------------------------------------------------------------------------
# A real company file, made the way New Company makes one
# ---------------------------------------------------------------------------


def test_a_real_company_file_opens(data, tmp_path):
    made = tmp_path / "made"
    made.mkdir()
    path = made / "harbor-light-bakery.db"
    company_service._init_company_db("sqlite:///" + path.as_posix(), "Harbor Light")
    backup = data.outside / "harbor-light_20261201_101500.db"
    with closing(sqlite3.connect(path)) as source, closing(
        sqlite3.connect(backup)
    ) as dest:
        source.backup(dest)
    out = _picker(backup).open_backup("")
    assert out["success"] is True, out
    assert _listed() == [("Harbor Light", "harbor-light.db")]


def test_a_copy_half_brought_in_is_removed_at_the_next_start(data):
    folder = company_service.companies_dir()
    folder.mkdir(parents=True)
    company = _company_file(folder / "harbor-light-bakery.db", "Harbor Light Bakery")
    half = folder / ".incoming-0123456789abcdef.db"
    half.write_bytes(b"SQLite format 3\x00")
    backups = data.folder / "backups"
    backups.mkdir()
    sent = backups / ".incoming-fedcba9876543210.part"
    sent.write_bytes(b"SQLite format 3\x00")
    removed = company_file.sweep_stale_conversions(company)
    assert half.name in removed and sent.name in removed
    assert not half.exists() and not sent.exists() and company.exists()
