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
import os
import secrets
import sqlite3
import sys
import time
import types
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
    # The dialog helper imports the window library for its OPEN_DIALOG
    # constant; a test machine without it gets a stand-in, and _Window plays
    # the window either way.
    monkeypatch.setitem(sys.modules, "webview", types.SimpleNamespace(OPEN_DIALOG=10))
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
    # the name inside is the business's own, printed on its invoices and
    # reports: only the list entry (and its file name) tells the copy apart
    with closing(sqlite3.connect(made / "harbor-light-bakery-2.db")) as conn:
        assert conn.execute(
            "SELECT value FROM settings WHERE key = 'company_name'"
        ).fetchone() == ("Harbor Light Bakery",)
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
    assert wrong["error"] == backup_files.WRONG_KEY_MESSAGE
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
    # the key was made on the other computer, on a date the backup does not
    # carry: no date is made up from this open, and Settings says where the
    # key came from
    assert ring["recovery_made_at"] is None
    status = company_keyring.status(opened)
    assert status["recovery_made_at"] is None
    assert status["recovery_from_backup"] is True
    # opened with the key, and the sign-in page may set a new administrator
    # password with the recovery key (#719)
    assert data.launched[0]["key"] == key
    assert api._recovery_key == recovery.strip()
    # the bridge never hands the key to the page
    assert "key" not in out and all(not isinstance(v, bytes) for v in out.values())


def test_a_cancelled_dialog_changes_nothing(data):
    api = _picker(None)
    api._startup_status = "a line left from an earlier open"
    out = api.open_backup("")
    assert out == {"success": False, "cancelled": True}
    assert _listed() == []
    assert api.startup_status() == {"text": ""}


def test_cancel_in_the_recovery_key_box_clears_its_sentence():
    """A wrong key's red sentence goes with the box, as Cancel in the Open
    dialog clears the status."""
    html = dl.PICKER_HTML
    hide = html[html.index("function hideBackupKey()") :]
    hide = hide[: hide.index("\n}") + 2]
    assert "setStatus('')" in hide
    assert 'onclick="hideBackupKey()">Cancel</button>' in html


def test_the_status_line_follows_the_open_once_the_file_is_chosen(data):
    """While the backup is checked, brought up to date and started, the
    first screen's start-up watch reads what is happening, not "Choose the
    backup file…"."""
    src = _books_at(
        data.outside / "harbor-light-bakery_20260101_090000.db",
        migration_floor.MIGRATION_FLOOR,
        "Harbor Light Bakery",
        ("owner",),
    )
    api = _picker(src)
    seen = []
    dialog = api._window.create_file_dialog

    def _dialog(*args, **kwargs):
        seen.append(("dialog", api.startup_status()["text"]))
        return dialog(*args, **kwargs)

    api._window.create_file_dialog = _dialog
    set_status = api._set_startup_status

    def _record(text):
        seen.append(("status", text))
        set_status(text)

    api._set_startup_status = _record
    api._startup_status = "a line left from an earlier open"
    out = api.open_backup("")
    assert out["success"] is True, out
    # nothing stale while the dialog is up; the lines once it returned
    assert seen[:2] == [("status", ""), ("dialog", "")]
    assert [t for kind, t in seen[2:]] == [
        "Opening the backup",
        "Bringing the backup up to this version",
        "Starting Harbor Light Bakery",
    ]
    # the server's own start-up lines follow; its "" keeps the line shown
    on_progress = data.launched[0]["on_progress"]
    on_progress("")
    assert api.startup_status() == {"text": "Starting Harbor Light Bakery"}
    on_progress("Checking account balances against the ledger")
    assert api.startup_status()["text"] == (
        "Checking account balances against the ledger"
    )
    # the page polls this from before the bridge call, and a poll answered
    # after the call returned never covers the sentence set then
    html = dl.PICKER_HTML
    body = html[html.index("async function openBackup(") :]
    assert body.index("watchStartup()") < body.index("api.open_backup(")
    watch = html[html.index("function watchStartup()") :]
    watch = watch[: watch.index("\n}") + 2]
    assert "!stopped" in watch and "stopped = true" in watch


def test_a_backup_at_this_version_skips_the_migration_line(data):
    """A backup that needs no migrations never says it is being brought up
    to this version."""
    src = _company_file(data.outside / "good.db", "Harbor Light Bakery")
    api = _picker(src)
    seen = []
    set_status = api._set_startup_status

    def _record(text):
        seen.append(text)
        set_status(text)

    api._set_startup_status = _record
    out = api.open_backup("")
    assert out["success"] is True, out
    assert seen == ["", "Opening the backup", "Starting Harbor Light Bakery"]


def test_a_refused_backup_leaves_no_start_up_line(data):
    api = _picker(data.outside / "missing.db")
    (data.outside / "missing.db").write_bytes(b"not a company file at all")
    api._startup_status = "a line left from an earlier open"
    out = api.open_backup("")
    assert out["success"] is False
    assert api.startup_status() == {"text": ""}


# ---------------------------------------------------------------------------
# The chosen file is untrusted input
# ---------------------------------------------------------------------------


def test_nothing_opens_the_chosen_file_as_a_database(data, monkeypatch):
    """The header is checked before any database open; every open of the
    copy being checked is read-only, of the copy in the data folder, never
    the chosen file, and nothing is attached. The one write is to the new
    company file, after every check."""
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
    added = company_service.companies_dir() / "harbor-light-bakery.db"
    for path, readonly in opened:
        assert readonly is True or path == added
        assert path != src
        assert path.parent == company_service.companies_dir()
    assert [p for p, ro in opened if not ro] == [added]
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
    long_ago = time.time() - company_file.INCOMING_STALE_SECONDS - 60
    for stale in (half, sent):
        os.utime(stale, (long_ago, long_ago))
    # one being sent or checked right now, for another company: kept
    live = backups / ".incoming-00112233aabbccdd.part"
    live.write_bytes(b"SQLite format 3\x00")
    removed = company_file.sweep_stale_conversions(company)
    assert half.name in removed and sent.name in removed
    assert not half.exists() and not sent.exists() and company.exists()
    assert live.exists() and live.name not in removed


# ---------------------------------------------------------------------------
# What the file says is untrusted too
# ---------------------------------------------------------------------------

# a 1x1 PNG
_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c63000100000500010d0a2db40000000049454e44ae426082"
)


def test_a_company_name_from_the_file_is_cleaned_and_shown_as_text(data):
    """A backup's company name reaches the first screen's list, where the
    company's logo shows it in a quoted attribute: control characters are
    taken out, the length is capped, and the page escapes quotes."""
    from app.services import company_logo

    stored = 'Harbor" onload="x()" <b>\x00\x1b\u202e' + "y" * 300
    src = _company_file(
        data.outside / "named.db",
        stored,
        extra_sql=(
            "CREATE TABLE stored_files (id INTEGER PRIMARY KEY, kind TEXT, "
            "content_type TEXT, data BLOB, missing INTEGER DEFAULT 0)",
        ),
    )
    with closing(sqlite3.connect(src)) as conn:
        conn.execute(
            "INSERT INTO stored_files (id, kind, content_type, data) "
            "VALUES (1, ?, 'image/png', ?)",
            (company_logo.KIND_LOGO, _PNG),
        )
        conn.execute("INSERT INTO settings VALUES (?, 'true')", (company_logo.SETTING,))
        conn.execute(
            "INSERT INTO settings VALUES (?, ?)",
            (company_logo._LOGO_PATH_KEY, "/api/uploads/logo/1"),
        )
        conn.commit()
    api = _picker(src)
    out = api.open_backup("")
    assert out["success"] is True, out
    ((name, _file),) = _listed()
    assert name == backup_files.clean_name(stored)
    assert len(name) == 100
    assert not any(ord(ch) < 32 or ch == "\u202e" for ch in name)
    assert name.startswith('Harbor" onload="x()" <b>')
    listed = api.list_companies()["companies"]
    assert listed[0]["logo"].startswith("data:image/png;base64,")
    # the page writes every name with esc(), which escapes both quotes
    body = dl.PICKER_HTML[dl.PICKER_HTML.index("function esc(s)") :]
    body = body[: body.index("}") + 1]
    assert "replace(/\"/g, '&quot;')" in body
    assert "replace(/'/g, '&#39;')" in body
    assert "innerHTML" not in body
    assert "alt=\"' + esc(c.name) + '\"" in dl.PICKER_HTML


@pytest.mark.parametrize("stored", ["", "   ", "\x00\x01\x7f"])
def test_a_backup_with_no_usable_name_is_listed_as_company(data, stored):
    src = _company_file(data.outside / "blank.db", stored)
    assert _picker(src).open_backup("")["success"] is True
    assert _listed() == [("Company", "company.db")]


def test_the_opened_company_has_an_id_of_its_own(data):
    """A sign-in to the original company was made under its id and restore
    mark: the copy gets its own, so that sign-in does not open it."""
    from app.services import auth

    src = _company_file(
        data.outside / "harbor.db",
        "Harbor Light Bakery",
        extra_sql=(
            f"INSERT INTO settings VALUES ('{auth.COMPANY_SESSION_SETTING}', 'a' )",
            f"INSERT INTO settings VALUES ('{auth.RESTORE_MARK_SETTING}', 'b')",
        ),
    )
    assert _picker(src).open_backup("")["success"] is True
    opened = company_service.company_db_path("harbor-light-bakery.db")
    with closing(sqlite3.connect(opened)) as conn:
        rows = dict(
            conn.execute(
                "SELECT key, value FROM settings WHERE key IN (?, ?)",
                (auth.COMPANY_SESSION_SETTING, auth.RESTORE_MARK_SETTING),
            ).fetchall()
        )
        counts = conn.execute(
            "SELECT count(*) FROM settings WHERE key IN (?, ?)",
            (auth.COMPANY_SESSION_SETTING, auth.RESTORE_MARK_SETTING),
        ).fetchone()[0]
    assert counts == 2
    assert rows[auth.COMPANY_SESSION_SETTING] not in ("", "a")
    assert rows[auth.RESTORE_MARK_SETTING] not in ("", "b")


@pytest.mark.skipif(not company_file.available(), reason="no SQLCipher here")
def test_a_file_that_only_looks_encrypted_says_it_may_not_be_a_backup(data):
    """Random bytes in whole pages look like an encrypted file from outside:
    the question for its recovery key says the file may not be a backup at
    all, and a key that does not open it says so again."""
    src = data.outside / "archive.tar"
    src.write_bytes(secrets.token_bytes(8192))
    api = _picker(src)
    asked = api.open_backup("")
    assert asked["needs_key"] is True
    assert asked["error"] == backup_files.NEEDS_KEY_MESSAGE
    assert "not a SlowBooks Pro company backup" in asked["error"]
    wrong = api.open_backup(company_keyring.new_recovery_key())
    assert wrong["success"] is False
    assert wrong["error"] == backup_files.WRONG_KEY_MESSAGE
    assert _listed() == [] and _company_dir_files() == []
    assert data.launched == []


# ---------------------------------------------------------------------------
# Brought up to this version, or not added at all
# ---------------------------------------------------------------------------


def _books_at(path, revision, name, usernames):
    """A company file made by an older version: the migrations up to
    ``revision`` only, with a company name and users in it."""
    from alembic import command

    cfg, _script = backup_service._migration_script()
    cfg.attributes["database_url"] = "sqlite:///" + Path(path).as_posix()
    command.upgrade(cfg, revision)
    with closing(sqlite3.connect(path)) as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES ('company_name', ?)", (name,)
        )
        for username in usernames:
            conn.execute(
                "INSERT INTO users (username, display_name, password_hash, role, "
                "is_active, created_at) VALUES (?, ?, 'x', 'admin', 1, "
                "CURRENT_TIMESTAMP)",
                (username, username),
            )
        conn.commit()
    return Path(path)


def test_a_backup_from_an_older_version_is_brought_up_to_date(data):
    src = _books_at(
        data.outside / "harbor-light-bakery_20260101_090000.db",
        migration_floor.MIGRATION_FLOOR,
        "Harbor Light Bakery",
        ("owner", "clerk"),
    )
    out = _picker(src).open_backup("")
    assert out["success"] is True, out
    opened = company_service.company_db_path("harbor-light-bakery.db")
    with closing(sqlite3.connect(opened)) as conn:
        revisions = [
            r[0] for r in conn.execute("SELECT version_num FROM alembic_version")
        ]
    assert revisions == [_head()]
    assert _users(opened) == ["owner", "clerk"]
    assert _listed() == [("Harbor Light Bakery", "harbor-light-bakery.db")]


@pytest.mark.parametrize("step", ["_bring_up_to_date", "_new_identity"])
def test_a_backup_that_fails_after_it_is_copied_leaves_nothing(data, monkeypatch, step):
    def _fails(*args, **kwargs):
        raise RuntimeError("stopped part-way")

    monkeypatch.setattr(backup_files, step, _fails)
    src = _company_file(data.outside / "harbor.db", "Harbor Light Bakery")
    out = _picker(src).open_backup("")
    assert out["success"] is False
    assert out["code"] in ("not_updated", "unreadable")
    assert _listed() == [] and _company_dir_files() == []
    assert data.launched == []


class _Running:
    def poll(self):
        return None


def test_a_backup_is_not_opened_while_a_company_is_open(data):
    """The bridge is the app window's too: with a company open, nothing is
    asked, added or started."""
    made = _company_file(data.outside / "b.db", "Riverbend Farm")
    api = _picker(made)
    api._server = _Running()
    out = api.open_backup("")
    assert out["success"] is False
    assert api._window.asked == 0
    assert _listed() == [] and data.launched == []


def test_an_opened_backup_never_replaces_a_file_made_a_moment_before(data, monkeypatch):
    """The file name is checked free and then taken: a file that appears in
    between keeps its place, and the opened backup takes the next name."""
    folder = company_service.companies_dir()
    folder.mkdir(parents=True, exist_ok=True)
    there = _company_file(folder / "riverbend-farm.db", "Someone else's")
    real = backup_files._free_name
    calls = []

    def _racing(stored, manifest, where):
        calls.append(stored)
        if len(calls) == 1:
            return "Riverbend Farm", there.name  # was free when looked at
        return real(stored, manifest, where)

    monkeypatch.setattr(backup_files, "_free_name", _racing)
    made = _company_file(data.outside / "b.db", "Riverbend Farm")
    out = _picker(made).open_backup("")
    assert out.get("success"), out
    with closing(sqlite3.connect(there)) as conn:
        assert conn.execute("SELECT value FROM settings").fetchone()[0] == (
            "Someone else's"
        )
    assert [f for _, f in _listed()] != [there.name]
