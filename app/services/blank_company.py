# ============================================================================
# The blank company file a new company starts as a copy of (#1961).
#
# Making a company file runs every migration from the first one, which is
# most of the time a new company takes. A file migrated to this build's
# schema holds nothing of any one company: the name, the chart of accounts,
# the type and everything else are written after the migration. So the
# first new company an install makes builds one blank file the slow way and
# keeps it, and every later one starts as a copy of it and is then seeded
# exactly as before.
#
# The rules it keeps:
#
#   * Company FILES of this install only (a new file in the companies
#     folder). A PostgreSQL database, and a file anywhere else, is migrated
#     as it always was.
#   * The kept file is named for what it was built from: the migration
#     head, and a digest of this build's version, its SQLite library and
#     the migration scripts themselves. A kept file of any other name is
#     never used and is removed.
#   * It is built under another name and moved into place only when it is
#     whole, checked and closed, under a lock that holds across threads and
#     processes (the desktop app runs a server per open company on one data
#     folder). Whoever cannot take the lock makes their company the slow
#     way and touches nothing here.
#   * The copy is checked before it is used: it opens, it is sound, it is
#     at this build's head, and its views and triggers are this build's.
#     Anything wrong, with the kept file or the copy, and both are removed
#     and the company is made the slow way. ``start`` never raises.
#   * The rows some migrations insert carry the time they were made. In
#     the copy they are set to now, so a company made in March from a blank
#     built in January does not say January.
#
# The folder is <data dir>/blank-company/. Nothing reads it but this
# module: the company list is companies.json, the files beside it that the
# app and the install script look for are *.db (here and in companies/),
# backups are in backups/ and uploads in uploads/.
# ============================================================================

from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
import shutil
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

FOLDER_NAME = "blank-company"
SUFFIX = ".blank"
LOCK_FILE_NAME = ".lock"
BUILDING_SUFFIX = ".building"

# The columns that say when a row was made and last changed.
STAMP_COLUMNS = ("created_at", "updated_at")
# The two ways the app writes a time: the database's own CURRENT_TIMESTAMP,
# and a Python datetime. Both are UTC.
_STAMP_FORMATS = (
    (re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d"), "%Y-%m-%d %H:%M:%S"),
    (re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{6}"), "%Y-%m-%d %H:%M:%S.%f"),
)
# What SQLite keeps beside a database while it is written.
_SIDE_FILES = ("-journal", "-wal", "-shm")

_lock = threading.Lock()
_heads: dict[str, tuple[str, ...]] = {}


class NotUsable(Exception):
    """The kept file, or a copy of it, is not what a new company may start
    as. What it says goes to the log only."""


def folder() -> Path:
    from app.services import company_service

    return company_service.data_dir() / FOLDER_NAME


def _identity() -> tuple[tuple[str, ...], str]:
    """(this build's migration heads, the kept file's name). The name
    changes with anything that changes what a fresh migration makes: the
    scripts, this build (the views and triggers are its code, and scripts
    call its code), and the SQLite library that writes the schema down."""
    import app
    from app.services import company_service

    cfg = company_service._alembic_config()
    scripts = hashlib.sha256()
    versions = Path(cfg.get_main_option("script_location")) / "versions"
    for script in sorted(versions.iterdir(), key=lambda found: found.name):
        if script.is_file():
            scripts.update(script.name.encode("utf-8") + b"\0")
            scripts.update(hashlib.sha256(script.read_bytes()).digest())
    key = scripts.hexdigest()
    heads = _heads.get(key)
    if heads is None:
        from alembic.script import ScriptDirectory

        heads = tuple(sorted(ScriptDirectory.from_config(cfg).get_heads()))
        if not heads:
            raise NotUsable("the migrations name no head")
        _heads[key] = heads
    made_by = "\0".join((key, app.__version__, sqlite3.sqlite_version))
    digest = hashlib.sha256(made_by.encode("utf-8")).hexdigest()[:16]
    return heads, "-".join(heads) + "." + digest + SUFFIX


def _new_company_file(url: str) -> Path | None:
    """The file ``url`` names when it is a new file in this install's
    companies folder, which is the one thing made from the blank."""
    from app.services import company_service
    from app.services.company_file import sqlite_path

    path = sqlite_path(url)
    if path is None or "?" in path.name:
        return None
    try:
        # the name as the disk has it, and only a file directly in the
        # companies folder: the containment check a new company file's
        # name gets where it is made (manifest_create_company), normpath
        # then startswith, before anything on the disk is touched
        root = os.path.normpath(os.path.realpath(company_service.companies_dir()))
        candidate = os.path.normpath(os.path.realpath(str(path)))
        if not candidate.startswith(root + os.sep):
            return None
        if os.path.dirname(candidate) != root:
            return None
        target = Path(candidate)
        if target.exists():
            return None
    except OSError:
        return None
    return target


def _remove(path: Path) -> None:
    """Remove a database file and what SQLite keeps beside it."""
    for suffix in ("", *_SIDE_FILES):
        try:
            path.with_name(path.name + suffix).unlink(missing_ok=True)
        except OSError:
            logger.warning("could not remove %s", path.name + suffix)


def _sweep(home: Path, keep: str) -> None:
    """Remove everything in the folder but this build's kept file: a blank
    built at another head or by another build, and what a build that was
    cut short left. Called with the lock held, so nothing here is in use."""
    for found in home.iterdir():
        if found.name in (keep, LOCK_FILE_NAME) or not found.is_file():
            continue
        try:
            found.unlink()
        except OSError:
            logger.warning("could not remove %s", found.name)


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _restamp(conn) -> None:
    """Set every row's created and updated times to now, in every table
    that has rows and those columns, each in the form it was written in.
    A table this cannot be done to quietly (a trigger on it, a time in a
    form not known here) is a reason not to use the blank at all."""
    now = datetime.now(timezone.utc)
    tables = [
        name
        for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite!_%' ESCAPE '!'"
        )
    ]
    for table in tables:
        columns = [
            row[1]
            for row in conn.execute(f"PRAGMA table_info({_quoted(table)})")
            if row[1] in STAMP_COLUMNS
        ]
        if not columns:
            continue
        if conn.execute(f"SELECT 1 FROM {_quoted(table)} LIMIT 1").fetchone() is None:
            continue
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'trigger' AND tbl_name = ?",
            (table,),
        ).fetchone():
            raise NotUsable(f"{table} has rows and a trigger")
        for column in columns:
            written = [
                value
                for (value,) in conn.execute(
                    f"SELECT DISTINCT {_quoted(column)} FROM {_quoted(table)} "
                    f"WHERE {_quoted(column)} IS NOT NULL"
                )
            ]
            if not written:
                continue
            form = next(
                (
                    form
                    for pattern, form in _STAMP_FORMATS
                    if all(
                        isinstance(value, str) and pattern.fullmatch(value)
                        for value in written
                    )
                ),
                None,
            )
            if form is None:
                raise NotUsable(f"{table}.{column} holds a time in another form")
            conn.execute(
                f"UPDATE {_quoted(table)} SET {_quoted(column)} = ? "
                f"WHERE {_quoted(column)} IS NOT NULL",
                (now.strftime(form),),
            )
    conn.commit()


def _check(path: Path, heads: tuple[str, ...], *, restamp: bool = False) -> None:
    """Raise unless the file at ``path`` is a whole, closed database at this
    build's head with this build's views and triggers; with ``restamp``,
    set its rows' times to now as well. The file is closed again after."""
    from app import db_definitions

    if not path.is_file():
        raise NotUsable(f"{path.name} is not there")
    conn = sqlite3.connect(str(path))
    try:
        if conn.execute("PRAGMA journal_mode").fetchone()[0].lower() != "delete":
            raise NotUsable(f"{path.name} keeps a write-ahead log")
        if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise NotUsable(f"{path.name} is damaged")
        at = {row[0] for row in conn.execute("SELECT version_num FROM alembic_version")}
        if at != set(heads):
            raise NotUsable(f"{path.name} is at {sorted(at)}, not {list(heads)}")
        if not db_definitions.file_is_this_builds(conn):
            raise NotUsable(f"{path.name} has another build's views or triggers")
        if restamp:
            _restamp(conn)
    finally:
        conn.close()
    for suffix in _SIDE_FILES:
        if path.with_name(path.name + suffix).exists():
            raise NotUsable(f"{path.name} was left with a {suffix} file")


def _build(kept: Path, heads: tuple[str, ...]) -> None:
    """Migrate a new file to head under another name, and move it to
    ``kept`` only once it is whole, checked, closed and on the disk: a
    build cut short leaves nothing that looks like a kept file."""
    from app.services import company_service

    building = kept.with_name(
        f".{kept.name}.{os.getpid()}.{secrets.token_hex(4)}{BUILDING_SUFFIX}"
    )
    try:
        company_service._migrate_to_head("sqlite:///" + building.as_posix())
        _check(building, heads)
        # opened for writing: Windows flushes no file opened only to read
        with open(building, "r+b") as written:
            os.fsync(written.fileno())
        os.replace(building, kept)
    except BaseException:
        _remove(building)
        raise


def _copy(kept: Path, target: Path) -> None:
    """Copy the kept file's bytes to ``target``, which must not be there.

    A plain copy of the file, not SQLite's backup call: the kept file was
    closed before it was moved into place, is never written again and is
    read only with the lock held, so its bytes are the whole database, and
    the copy is the same file a migration would have left, page for page.
    The new file is made with the permissions SQLite gives a database it
    makes (0644 less the umask), as a company file made the slow way has."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = os.open(target, flags, 0o644)
    try:
        with os.fdopen(fd, "wb") as out, open(kept, "rb") as blank:
            shutil.copyfileobj(blank, out, 1024 * 1024)
            out.flush()
            os.fsync(out.fileno())
    except BaseException:
        _remove(target)
        raise


def _start(target: Path) -> bool:
    from app.services import firm_store

    heads, name = _identity()
    home = folder()
    home.mkdir(parents=True, exist_ok=True)
    with _lock, firm_store._between_processes(home / LOCK_FILE_NAME) as held:
        if not held:
            # another process may be building or replacing the kept file
            return False
        kept = home / name
        _sweep(home, name)
        if not kept.exists():
            _build(kept, heads)
        try:
            _copy(kept, target)
        except FileExistsError:
            return False  # someone else's file: not ours to write or remove
        except BaseException:
            _remove(kept)
            raise
        try:
            _check(target, heads, restamp=True)
        except BaseException:
            _remove(target)
            _remove(kept)
            raise
        return True


def start_file(target: Path) -> bool:
    """The same for a file that is not a company's: the home file the
    desktop window's server starts on at a firm's install
    (app/services/firm_window.py). ``target`` must not be there. True when
    it is there and at this build's head; False, with nothing left at
    ``target``, when the caller must migrate it from nothing. Never raises."""
    try:
        if target.exists():
            return False
        return _start(target)
    except Exception:
        logger.exception("Not started from the blank company file; migrating")
        return False


def start(url: str) -> bool:
    """Make the new company file at ``url`` a copy of this install's blank
    company file, building that first if this build has none. True when
    the file is there, migrated to head and ready to be seeded; False when
    the caller must migrate it the slow way, with no file left at ``url``.
    Never raises: the slow way is what runs when anything is in doubt."""
    try:
        target = _new_company_file(url)
        if target is None:
            return False
        return _start(target)
    except Exception:
        logger.exception("Not started from the blank company file; migrating")
        return False
