"""A backup made when the company closes (#1538).

A setting under Settings -> Backups, off until an administrator turns it
on. When it is on, closing the company makes one backup, in the fixed
backups folder, the same way Create Backup does; the last so many (5, or 1
to 30) are kept and older automatic ones are removed. A backup made by hand
is never removed: only a backup whose record says it was made at close is.
A backup that cannot be made never holds the close: nothing older is
removed, and an administrator sees why the next time the company opens,
until they dismiss it. An encrypted company's automatic backups are
encrypted under its key, like the ones made by hand, and never made
without it. A PostgreSQL company has it wherever Create Backup works there
(pg_dump installed); elsewhere it cannot be turned on, and says why.

Every password, secret and key here is made at run time.
"""

import json
import os
import secrets
import shutil
import sqlite3
import types
from contextlib import closing
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import desktop_launcher as dl
from app.main import app
from app.models.backups import Backup
from app.models.users import ROLE_BOOKKEEPER, User
from app.services import auth as auth_service
from app.services import backup_service, close_backup, company_file

URL = "/api/backups/at-close"
CLOSING = "/api/auth/company-closing"


class _KeepTheTestConnection:
    """The suite's engine must stay open (see test_backups_per_company)."""

    def dispose(self):
        pass


def _make_books(path, value="original", key=None):
    with closing(company_file.connect_raw(path, key)) as conn:
        conn.execute("CREATE TABLE settings (key TEXT, value TEXT)")
        conn.execute("INSERT INTO settings VALUES ('company_name', 'Harbor Light')")
        conn.execute("CREATE TABLE t (v TEXT)")
        conn.execute("INSERT INTO t VALUES (?)", (value,))
        conn.commit()


@pytest.fixture(autouse=True)
def _each_close_afresh():
    close_backup.forget_closes()
    yield
    close_backup.forget_closes()


@pytest.fixture
def books(tmp_path, monkeypatch, client):
    import app.database as db_module

    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("SLOWBOOKS_DESKTOP", raising=False)
    live = tmp_path / "companies" / "harbor-light.db"
    live.parent.mkdir()
    _make_books(live)
    backups = tmp_path / "backups"
    backups.mkdir()
    monkeypatch.setattr(backup_service, "DATABASE_URL", "sqlite:///" + live.as_posix())
    monkeypatch.setattr(backup_service, "BACKUP_DIR", backups)
    monkeypatch.setattr(db_module, "engine", _KeepTheTestConnection())
    return SimpleNamespace(live=live, backups=backups)


def _turn_on(client, keep=None):
    body = {"enabled": True}
    if keep is not None:
        body["keep"] = keep
    r = client.put(URL, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _close(db_session):
    """One close of the company, as the launcher's ask or the shutdown runs it."""
    close_backup.forget_closes()
    return close_backup.make_at_close_backup(db_session)


def _files(books):
    return sorted(p.name for p in books.backups.iterdir() if not p.name.startswith("."))


def _hand_backup(client):
    r = client.post("/api/backups")
    assert r.status_code == 200, r.text
    return r.json()["filename"]


def _user(db_session, role):
    password = secrets.token_urlsafe(16)
    name = f"{role}-{secrets.token_hex(3)}"
    db_session.add(
        User(
            username=name,
            display_name=name,
            password_hash=auth_service.hash_password(password),
            role=role,
            is_active=True,
        )
    )
    db_session.commit()
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": name, "password": password})
    assert r.status_code == 200, r.text
    return c


def _token(client, role="bookkeeper", **extra):
    r = client.post(
        "/api/tokens",
        json={"label": f"t-{secrets.token_hex(3)}", "role": role, **extra},
    )
    assert r.status_code == 201, r.text
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return c


# ---------------------------------------------------------------------------
# The setting
# ---------------------------------------------------------------------------


def test_it_is_off_by_default_and_a_close_makes_nothing(client, books, db_session):
    st = client.get(URL).json()
    assert st["enabled"] is False
    assert st["keep"] == 5 and (st["keep_min"], st["keep_max"]) == (1, 30)
    assert st["available"] is True and st["notice"] is None
    assert _close(db_session) == {"skipped": "off"}
    assert _files(books) == []


def test_an_administrator_turns_it_on_and_sets_how_many(client, books):
    st = _turn_on(client, keep=12)
    assert st["enabled"] is True and st["keep"] == 12
    assert client.get(URL).json()["keep"] == 12
    r = client.put(URL, json={"enabled": False})
    assert r.status_code == 200 and r.json()["enabled"] is False
    assert r.json()["keep"] == 12  # kept as it was


@pytest.mark.parametrize("keep", [0, 31, -1, "abc", "2.5", ""])
def test_the_number_kept_is_one_to_thirty(client, books, keep):
    r = client.put(URL, json={"enabled": True, "keep": keep})
    assert r.status_code == 422, r.text
    assert "between 1 and 30" in r.json()["detail"]
    assert client.get(URL).json()["enabled"] is False  # nothing saved


def test_save_settings_never_carries_it(client, books):
    """The page's own Save Settings (PUT /api/settings) drops the keys: only
    the route that checks them turns it on."""
    r = client.put(
        "/api/settings", json={"backup_at_close": "true", "backup_at_close_keep": "30"}
    )
    assert r.status_code == 200, r.text
    st = client.get(URL).json()
    assert st["enabled"] is False and st["keep"] == 5


def test_only_an_administrator_signed_in_turns_it_on(client, books, db_session):
    keeper = _user(db_session, ROLE_BOOKKEEPER)
    assert keeper.put(URL, json={"enabled": True}).status_code == 403
    assert keeper.post(f"{URL}/dismiss").status_code == 403
    # a bookkeeper reads the setting, never the notice
    st = keeper.get(URL)
    assert st.status_code == 200 and st.json()["notice"] is None
    # an API token (the AI assistant's included) never changes it, even one
    # an administrator let make backups
    for token in (_token(client), _token(client, allow_backups=True)):
        r = token.put(URL, json={"enabled": True})
        assert r.status_code == 403, r.text
        assert token.post(f"{URL}/dismiss").status_code == 403
    assert client.get(URL).json()["enabled"] is False


# ---------------------------------------------------------------------------
# Making one, and keeping the last so many
# ---------------------------------------------------------------------------


def test_a_close_makes_a_backup_marked_as_made_at_close(client, books, db_session):
    _turn_on(client)
    out = _close(db_session)
    name = out["made"]
    assert name.startswith("harbor-light_") and "-at-close" in name
    assert _files(books) == [name]
    with closing(sqlite3.connect(books.backups / name)) as conn:
        assert conn.execute("SELECT v FROM t").fetchone()[0] == "original"
    row = db_session.query(Backup).filter(Backup.filename == name).one()
    assert row.backup_type == "at-close"
    listed = {b["filename"]: b for b in client.get("/api/backups").json()}
    assert listed[name]["backup_type"] == "at-close"
    # nothing half-written is left beside it, nor the claim
    assert [
        p.name for p in books.backups.iterdir() if p.name.endswith(".partial")
    ] == []
    assert not close_backup._claim_path(books.backups, "harbor-light").exists()


def _ticking_clock(monkeypatch):
    """Each backup a second after the last, so each has a name of its own."""
    from datetime import datetime, timedelta

    start = datetime(2026, 12, 1, 9, 0, 0)
    ticks = iter(range(10_000))

    class Ticking(datetime):
        @classmethod
        def now(cls, tz=None):
            return start + timedelta(seconds=next(ticks))

    monkeypatch.setattr(backup_service, "datetime", Ticking)


def test_it_keeps_the_newest_and_never_removes_one_made_by_hand(
    client, books, db_session, monkeypatch
):
    _ticking_clock(monkeypatch)
    _turn_on(client, keep=2)
    by_hand = [_hand_backup(client)]
    made = []
    for _ in range(4):
        made.append(_close(db_session)["made"])
        by_hand.append(_hand_backup(client))
    # a file named like an automatic one, with no record saying it is one
    # (copied into the folder by someone), is never removed either
    lookalike = "harbor-light_20200101_000000-at-close.db"
    shutil.copy2(books.backups / made[-1], books.backups / lookalike)
    out = _close(db_session)
    made.append(out["made"])
    left = set(_files(books))
    assert set(by_hand) <= left
    assert lookalike in left
    assert set(made[-2:]) <= left
    assert not (set(made[:-2]) & left)
    assert set(out["removed"]) == {made[2]}  # the two before were removed earlier
    assert client.get(URL).json()["kept"] == 2
    # their records went with them; the hand-made ones' stayed
    names = {r.filename for r in db_session.query(Backup).all()}
    assert not (set(made[:-2]) & names) and set(by_hand) <= names


def test_another_companys_automatic_backups_are_not_its_to_remove(
    client, books, db_session
):
    """A restored backup can bring another company's records: their files
    are named for that company and stay."""
    _turn_on(client, keep=1)
    other = "riverbend_20260101_000000-at-close.db"
    shutil.copy2(books.live, books.backups / other)
    db_session.add(Backup(filename=other, file_size=1, backup_type="at-close"))
    db_session.commit()
    _close(db_session)
    _close(db_session)
    assert other in _files(books)


# ---------------------------------------------------------------------------
# A backup that cannot be made
# ---------------------------------------------------------------------------


def _admin_notice(client):
    return client.get(URL).json()["notice"]


def test_a_failed_backup_removes_nothing_and_leaves_a_notice(
    client, books, db_session, monkeypatch
):
    _turn_on(client, keep=1)
    first = _close(db_session)["made"]
    monkeypatch.setattr(
        backup_service,
        "create_backup",
        lambda *a, **k: {"success": False, "error": "copy failed"},
    )
    out = _close(db_session)
    assert out == {"failed": close_backup.COPY_FAILED}
    assert _files(books) == [first]  # the older one is not removed
    notice = _admin_notice(client)
    assert notice["reason"] == close_backup.COPY_FAILED and notice["at"]
    # until dismissed, however often it is read
    assert _admin_notice(client) == notice
    r = client.post(f"{URL}/dismiss")
    assert r.status_code == 200 and r.json()["notice"] is None
    assert _admin_notice(client) is None


def test_a_later_close_that_makes_its_backup_clears_the_notice(
    client, books, db_session, monkeypatch
):
    """Round 13 (K2): the notice said the backup was not made when the
    company "last closed" after a later close had made one. A close that
    makes its backup clears the earlier failure, from the books and from the
    copy it makes; a close that fails again says its own reason."""
    _turn_on(client, keep=5)
    made = backup_service.create_backup
    monkeypatch.setattr(
        backup_service,
        "create_backup",
        lambda *a, **k: {"success": False, "error": "copy failed"},
    )
    assert _close(db_session) == {"failed": close_backup.COPY_FAILED}
    assert _admin_notice(client)["reason"] == close_backup.COPY_FAILED

    monkeypatch.setattr(backup_service, "create_backup", made)
    good = _close(db_session)["made"]
    assert _admin_notice(client) is None
    db_session.expire_all()
    assert not (close_backup._get(db_session, close_backup.SETTING_FAILED) or "")
    # the copy made at that close does not carry the earlier failure either
    with closing(sqlite3.connect(books.backups / good)) as conn:
        kept = conn.execute(
            "SELECT value FROM settings WHERE key = ?",
            (close_backup.SETTING_FAILED,),
        ).fetchall()
    assert all(not v for (v,) in kept), kept

    # a close that fails again is told with its own reason, and Dismiss
    # still clears it
    monkeypatch.setattr(
        close_backup.shutil,
        "disk_usage",
        lambda path: types.SimpleNamespace(total=1, used=1, free=1024),
    )
    assert _close(db_session) == {"failed": close_backup.DISK_FULL}
    assert _admin_notice(client)["reason"] == close_backup.DISK_FULL
    client.post(f"{URL}/dismiss")
    assert _admin_notice(client) is None


def test_clearing_the_notice_never_holds_the_close(
    client, books, db_session, monkeypatch
):
    """A failure to clear the earlier record is logged; the backup is still
    made (a failed write never holds up closing)."""
    _turn_on(client)
    close_backup._record_failure(db_session, close_backup.COPY_FAILED)

    def refuse(*a, **k):
        raise RuntimeError("the settings could not be written")

    monkeypatch.setattr("app.services.settings_service.set_setting", refuse)
    out = _close(db_session)
    assert out.get("made"), out


def test_a_full_disk_is_named_and_no_copy_is_begun(
    client, books, db_session, monkeypatch
):
    _turn_on(client)
    began = []
    monkeypatch.setattr(
        backup_service, "create_backup", lambda *a, **k: began.append(1)
    )
    monkeypatch.setattr(
        close_backup.shutil,
        "disk_usage",
        lambda path: types.SimpleNamespace(total=1, used=1, free=1024),
    )
    assert _close(db_session) == {"failed": close_backup.DISK_FULL}
    assert began == [] and _files(books) == []
    assert _admin_notice(client)["reason"] == close_backup.DISK_FULL


@pytest.mark.skipif(
    os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="folder permissions do not bind here",
)
def test_a_folder_that_cannot_be_written_to_is_named(client, books, db_session):
    _turn_on(client)
    books.backups.chmod(0o500)
    try:
        assert _close(db_session) == {"failed": close_backup.READ_ONLY}
    finally:
        books.backups.chmod(0o700)
    assert _admin_notice(client)["reason"] == close_backup.READ_ONLY


def test_a_close_never_raises_whatever_breaks(client, books, db_session, monkeypatch):
    _turn_on(client)

    def boom(*a, **k):
        raise RuntimeError("anything at all")

    monkeypatch.setattr(backup_service, "create_backup", boom)
    assert _close(db_session) == {"failed": close_backup.UNKNOWN}
    assert not close_backup._claim_path(books.backups, "harbor-light").exists()


def test_a_close_cut_off_part_way_is_told_at_the_next_open(client, books, db_session):
    """The app stopped while it was making one (the launcher's wait ran out,
    End task): the claim and the half-written copy are left, never a backup
    that looks whole. The next open says so; the next close tidies up, and
    once it has made its backup the notice is gone (it describes the most
    recent close only, round 13)."""
    _turn_on(client)
    claim = close_backup._claim_path(books.backups, "harbor-light")
    claim.write_text(
        json.dumps(
            {
                "run": "an-earlier-run",
                "pid": 1,
                "ppid": -1,
                "started": "2026-12-01T10:00:00+00:00",
            }
        )
    )
    half = books.backups / ".harbor-light_20261201_100000-at-close.db.partial"
    half.write_bytes(b"half")
    assert _files(books) == []
    notice = _admin_notice(client)
    assert notice == {
        "at": "2026-12-01T10:00:00+00:00",
        "reason": close_backup.INTERRUPTED,
    }
    out = _close(db_session)
    assert out["made"] and not half.exists() and not claim.exists()
    assert _admin_notice(client) is None


# ---------------------------------------------------------------------------
# Two closes at once
# ---------------------------------------------------------------------------


def test_a_close_in_progress_elsewhere_is_not_repeated(client, books, db_session):
    """A server with several workers stops them all at once; one makes it."""
    _turn_on(client)
    claim = close_backup._claim_path(books.backups, "harbor-light")
    sibling = close_backup._me()
    sibling["run"] = "a-sibling-worker"
    claim.write_text(json.dumps(sibling))
    assert _close(db_session)["skipped"]
    assert _files(books) == [] and _admin_notice(client) is None
    # a sibling that has just finished one: none either
    claim.unlink()
    state = close_backup._me()
    state["run"] = "a-sibling-worker"
    state["finished"] = state.pop("started")
    close_backup._state_path(books.backups, "harbor-light").write_text(
        json.dumps(state)
    )
    assert _close(db_session)["skipped"]
    assert _files(books) == []


def test_the_desktop_has_no_siblings(client, books, db_session, monkeypatch):
    """The desktop's server is one process: a claim another run left is a
    close that was cut off, never a sibling's."""
    monkeypatch.setenv("SLOWBOOKS_DESKTOP", "1")
    _turn_on(client)
    left = close_backup._me()
    left["run"] = "the-last-time-it-was-open"
    close_backup._claim_path(books.backups, "harbor-light").write_text(json.dumps(left))
    recorded = []
    record = close_backup._record_failure
    monkeypatch.setattr(
        close_backup,
        "_record_failure",
        lambda db, reason, when=None: (
            recorded.append(reason),
            record(db, reason, when),
        ),
    )
    assert _close(db_session)["made"]
    # told as a close cut off part-way; the close that then made its backup
    # is the most recent one, so no notice is left (round 13)
    assert recorded == [close_backup.INTERRUPTED]
    assert _admin_notice(client) is None


def test_one_process_closes_each_company_once(client, books, monkeypatch):
    """The launcher's ask, then the shutdown that follows it: one backup."""
    seen = []
    monkeypatch.setattr(
        close_backup, "_close_one", lambda f: seen.append(f) or {"company": ""}
    )
    assert close_backup.run_at_close() == [{"company": ""}]
    assert close_backup.run_at_close() == []
    assert seen == [None]


def test_a_server_closes_every_company_it_opened(monkeypatch):
    import app.database as db_module

    seen = []
    monkeypatch.setattr(close_backup, "_close_one", lambda f: seen.append(f) or {})
    monkeypatch.setattr(
        db_module, "_company_engines", {"riverbend.db": object(), "oak.db": object()}
    )
    close_backup.run_at_close()
    assert seen == [None, "oak.db", "riverbend.db"]


# ---------------------------------------------------------------------------
# Encrypted company files, PostgreSQL
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not company_file.available(), reason="SQLCipher not installed")
def test_an_encrypted_companys_backup_is_encrypted_under_its_key(
    client, books, db_session, monkeypatch
):
    key = secrets.token_bytes(32)
    books.live.unlink()
    _make_books(books.live, value="secret", key=key)
    monkeypatch.setenv(company_file.KEY_ENV, key.hex())
    _turn_on(client)
    assert client.get(URL).json()["encrypted"] is True
    name = _close(db_session)["made"]
    copy = books.backups / name
    assert backup_service.is_encrypted_backup(copy)
    with closing(company_file.connect_raw(copy, key)) as conn:
        assert conn.execute("SELECT v FROM t").fetchone()[0] == "secret"


@pytest.mark.skipif(not company_file.available(), reason="SQLCipher not installed")
def test_an_encrypted_company_without_its_key_gets_no_copy_at_all(
    client, books, db_session, monkeypatch
):
    key = secrets.token_bytes(32)
    books.live.unlink()
    _make_books(books.live, key=key)
    _turn_on(client)
    monkeypatch.delenv(company_file.KEY_ENV, raising=False)
    monkeypatch.delenv(company_file.SECRET_ENV, raising=False)
    monkeypatch.setattr(company_file, "_runtime_key", None)
    assert _close(db_session) == {"failed": close_backup.NO_KEY}
    assert [p.name for p in books.backups.iterdir() if p.suffix == ".db"] == []


def test_postgres_without_pg_dump_cannot_turn_it_on(client, books, monkeypatch):
    monkeypatch.setattr(backup_service, "_is_sqlite", lambda: False)
    monkeypatch.setattr(close_backup.shutil, "which", lambda name: None)
    st = client.get(URL).json()
    assert st["available"] is False and st["postgres"] is True
    assert st["unavailable_reason"] == close_backup.NO_PG_DUMP
    r = client.put(URL, json={"enabled": True})
    assert r.status_code == 409 and r.json()["detail"] == close_backup.NO_PG_DUMP
    # off always saves
    assert client.put(URL, json={"enabled": False}).status_code == 200


def test_postgres_with_pg_dump_has_it_like_create_backup(
    client, books, db_session, monkeypatch
):
    monkeypatch.setattr(close_backup.shutil, "which", lambda name: "/usr/bin/pg_dump")
    monkeypatch.setattr(backup_service, "_is_sqlite", lambda: False)
    assert client.get(URL).json()["available"] is True
    _turn_on(client)
    asked = []

    def dump(db, **kw):
        asked.append(kw)
        return {"success": True, "filename": "bookkeeper_20261201_100000-at-close.sql"}

    monkeypatch.setattr(backup_service, "create_backup", dump)
    monkeypatch.setattr(backup_service, "company_slug", lambda: "bookkeeper")
    out = _close(db_session)
    assert out["made"].endswith(".sql")
    assert asked == [
        {
            "notes": close_backup.NOTES,
            "backup_type": "at-close",
            "tag": "at-close",
            "staged": True,
        }
    ]


# ---------------------------------------------------------------------------
# Who may ask for it at close
# ---------------------------------------------------------------------------


def _at(host="127.0.0.1"):
    return TestClient(app, client=(host, 40000))


@pytest.fixture
def close_secret(monkeypatch):
    secret = secrets.token_urlsafe(32)
    monkeypatch.setenv(close_backup.CLOSE_SECRET_ENV, secret)
    return secret


def test_the_launcher_asks_with_its_secret(close_secret, monkeypatch):
    monkeypatch.setattr(close_backup, "run_at_close", lambda: [{"made": "x.db"}])
    r = _at().post(CLOSING, headers={close_backup.CLOSE_SECRET_HEADER: close_secret})
    assert r.status_code == 200, r.text
    assert r.json() == {"companies": [{"made": "x.db"}]}


@pytest.mark.parametrize("how", ["no secret", "another secret", "network", "token"])
def test_nobody_else_can_ask(close_secret, monkeypatch, how):
    asked = []
    monkeypatch.setattr(close_backup, "run_at_close", lambda: asked.append(1) or [])
    headers = {close_backup.CLOSE_SECRET_HEADER: close_secret}
    host = "127.0.0.1"
    if how == "no secret":
        headers = {}
    elif how == "another secret":
        headers = {close_backup.CLOSE_SECRET_HEADER: secrets.token_urlsafe(32)}
    elif how == "network":
        host = "192.168.1.20"
    else:
        headers["Authorization"] = "Bearer sbp_" + secrets.token_urlsafe(24)
    assert _at(host).post(CLOSING, headers=headers).status_code == 403
    assert asked == []


def test_a_server_without_the_secret_answers_no_one(monkeypatch):
    monkeypatch.delenv(close_backup.CLOSE_SECRET_ENV, raising=False)
    r = _at().post(CLOSING, headers={close_backup.CLOSE_SECRET_HEADER: ""})
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# The launcher
# ---------------------------------------------------------------------------


def test_every_server_child_gets_this_runs_close_secret(monkeypatch):
    monkeypatch.setenv(close_backup.CLOSE_SECRET_ENV, "from-the-shell")
    for host in ("127.0.0.1", "0.0.0.0"):
        env = dl._server_env("sqlite:///x.db", 3999, host)
        assert env[close_backup.CLOSE_SECRET_ENV] == dl._CLOSE_SECRET
    assert len(dl._CLOSE_SECRET) >= 32


class _Proc:
    def __init__(self, served=True):
        self._slowbooks_port = 3999
        if served:
            self._slowbooks_served = True
        self.events = []
        self.alive = True

    def poll(self):
        return None if self.alive else 0

    def terminate(self):
        self.events.append("terminate")
        self.alive = False

    def wait(self, timeout=None):
        self.events.append(("wait", timeout))
        return 0

    def kill(self):
        self.events.append("kill")


def test_stop_server_asks_for_the_backup_before_it_stops(monkeypatch):
    proc = _Proc()
    monkeypatch.setattr(dl, "ask_for_close_backup", lambda p: p.events.append("asked"))
    dl.stop_server(proc)
    assert proc.events[:2] == ["asked", "terminate"]


def test_a_server_that_never_came_up_is_not_asked(monkeypatch):
    proc = _Proc(served=False)
    monkeypatch.setattr(dl, "ask_for_close_backup", lambda p: p.events.append("asked"))
    dl.stop_server(proc)
    assert "asked" not in proc.events


def test_the_ask_carries_the_secret_and_waits_for_the_backup(monkeypatch):
    sent = {}

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"companies": [{"made": "a.db"}]}).encode()

    class _Opener:
        def open(self, request, timeout=None):
            sent["url"] = request.full_url
            sent["secret"] = request.get_header(
                close_backup.CLOSE_SECRET_HEADER.capitalize()
            )
            sent["timeout"] = timeout
            return _Resp()

    monkeypatch.setattr(dl.urllib.request, "build_opener", lambda *a: _Opener())
    dl.ask_for_close_backup(_Proc())
    assert sent == {
        "url": "http://127.0.0.1:3999" + CLOSING,
        "secret": dl._CLOSE_SECRET,
        "timeout": dl.CLOSE_BACKUP_WAIT,
    }


def test_a_server_stopping_on_its_own_is_given_time_to_finish(monkeypatch):
    """Ctrl+C reached the server too: it no longer answers and is making the
    backup in its own shutdown, so it is waited for, never cut off."""

    class _Opener:
        def open(self, request, timeout=None):
            raise dl.urllib.error.URLError(ConnectionRefusedError())

    monkeypatch.setattr(dl.urllib.request, "build_opener", lambda *a: _Opener())
    proc = _Proc()
    dl.ask_for_close_backup(proc)
    assert proc.events == [("wait", dl.CLOSE_SHUTDOWN_WAIT)]


def test_a_slow_answer_never_holds_the_close_for_ever(monkeypatch):
    class _Opener:
        def open(self, request, timeout=None):
            raise TimeoutError("timed out")

    monkeypatch.setattr(dl.urllib.request, "build_opener", lambda *a: _Opener())
    proc = _Proc()
    dl.ask_for_close_backup(proc)  # returns; stop_server then stops it
    assert proc.events == []


def test_a_launcher_gone_without_asking_still_gets_the_backup(monkeypatch):
    seen = []
    monkeypatch.setattr(close_backup, "run_at_close", lambda: seen.append(1) or [])
    dl._close_backup_before_exit()
    assert seen == [1]

    def boom():
        raise RuntimeError("never stops the exit")

    monkeypatch.setattr(close_backup, "run_at_close", boom)
    dl._close_backup_before_exit()  # no exception


def test_the_staged_name_is_never_listed(books, client):
    name = "harbor-light_20261201_100000-at-close.db"
    (books.backups / backup_service.staging_name(name)).write_bytes(b"x")
    assert client.get("/api/backups").json() == []
    assert (
        backup_service._safe_backup_filename(backup_service.staging_name(name)) is None
    )
