# ============================================================================
# Backup/Restore Service — accessible from settings
# Feature 11: Database backup and restore
#
# PostgreSQL (Docker / server installs): pg_dump/pg_restore subprocess.
# SQLite (native desktop installs): a snapshot copy of the company's .db
# file via sqlite3's online backup API (consistent even with the app's own
# connections open). An encrypted company file (#290) is copied under its
# key, so its backups are ciphertext too; a restore leaves the books in the
# state they are in, whichever state the backup was in.
# ============================================================================

import logging
import os
import re
import shutil
import subprocess
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import DATABASE_URL
from app.models.backups import Backup
from app.services import company_file, storage
from app.services.backup_files import ARRIVED_TAG

logger = logging.getLogger(__name__)

BACKUP_DIR = storage.backups_root()
BACKUP_DIR.mkdir(parents=True, exist_ok=True)

# Strict filename allow-list. Backup files we create are named
# "<company>_YYYYMMDD_HHMMSS.db" (SQLite) or ".sql" (Postgres) — before
# 2.17.4 every company's were "slowbooks_YYYYMMDD_HHMMSS", which still
# list and restore. We accept any safe basename matching this character
# class with a known backup extension. NO path separators, NO ".."
# components -- this is the trust boundary that CodeQL needs to see at the
# start of restore_backup() before BACKUP_DIR / filename is constructed.
# Matched with re.fullmatch (not .match + ^...$): in Python `$` also matches
# just before a trailing "\n", so "evil.db\n" would slip through .match.
# The extension is split off first and the stem matched on its own: one
# pattern holding both a "." in the class and a literal "\." before the
# extension backtracks polynomially on a long run of those characters.
_BACKUP_STEM_RE = re.compile(r"[A-Za-z0-9_.-]+")
_BACKUP_EXTENSIONS = frozenset({"sql", "dump", "backup", "db"})

# Every company's backups share one folder, and the old names said nothing
# about whose they were (explore 2.17.3, macbase1 F25: Riverbend x3,
# NEONpulse x2 and Harbor Light x1, all "slowbooks_<date>_<time>.db"). The
# name now starts with the company's own part: its file name on the
# desktop, its database name on a server.
_NAME_RE = re.compile(
    r"^(?P<slug>.+)_(?P<stamp>\d{8}_\d{6})(?:-(?P<tag>[a-z0-9-]+))?"
    r"\.(?P<ext>sql|dump|backup|db)$"
)
LEGACY_SLUG = "slowbooks"
# The copy taken automatically just before a restore replaces the books.
PRE_RESTORE_TAG = "before-restore"


def staging_name(filename: str) -> str:
    """The name a backup is written under until it is whole (#1538): a dot
    first, so the folder's list never shows it, and renamed to ``filename``
    only once the copy is finished. A copy cut off part-way (the app stopped
    while closing) leaves this name, never a backup that looks whole."""
    return f".{filename}.partial"


def parse_backup_name(filename: str) -> dict | None:
    """{"slug", "stamp", "tag"} for a name this app makes, else None."""
    m = _NAME_RE.match(filename or "")
    return m.groupdict() if m else None


def company_slug() -> str:
    """This company's part of a backup file name: "harbor-light-bakery" for
    harbor-light-bakery.db, the database name on a server. Never the old
    anonymous "slowbooks", so a new name can always be told from an old one."""
    if _is_sqlite():
        path = _sqlite_db_path()
        stem = path.stem if path is not None else ""
    else:
        stem = _parse_db_url(DATABASE_URL)["dbname"]
    slug = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")[:60].strip("-")
    if not slug:
        slug = "company"
    return f"{slug}-books" if slug == LEGACY_SLUG else slug


def _new_backup_filename(tag: str | None = None) -> str:
    ext = "db" if _is_sqlite() else "sql"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"{company_slug()}_{stamp}" + (f"-{tag}" if tag else "")
    name = f"{base}.{ext}"
    n = 2
    while (BACKUP_DIR / name).exists():  # two in one second must not overwrite
        name = f"{base}-{n}.{ext}"
        n += 1
    return name


def _safe_backup_filename(filename: str) -> str | None:
    """Return a safe basename for a backup file, or None if invalid.

    Uses os.path.basename() to strip any path components — this is a
    sanitizer recognized by static analyzers (CodeQL py/path-injection)
    so the returned value is treated as path-safe at downstream sinks.
    Then enforces the strict regex / length / leading-dot rules.
    """
    if not filename or len(filename) > 255:
        return None
    # os.path.basename strips any directory component; if the input
    # contained separators, the result will differ from the input and we
    # reject it (keeps "files only" semantics rather than silently
    # accepting "evil/foo.sql" as "foo.sql").
    base = os.path.basename(filename)
    if base != filename:
        return None
    if base.startswith(".") or ".." in base:
        return None
    stem, dot, extension = base.rpartition(".")
    if not dot or extension not in _BACKUP_EXTENSIONS:
        return None
    if not _BACKUP_STEM_RE.fullmatch(stem):
        return None
    return base


def _is_sqlite() -> bool:
    return DATABASE_URL.startswith("sqlite")


def _sqlite_db_path() -> Path | None:
    """Filesystem path of the active SQLite database, or None when the URL
    isn't a file-backed SQLite database (e.g. sqlite:///:memory:). On a
    Server Edition server, the company this request works in (#358)."""
    from app.database import another_company_url

    url = another_company_url() or DATABASE_URL
    if not url.startswith("sqlite:///"):
        return None
    raw = url[len("sqlite:///") :]
    if not raw or raw == ":memory:":
        return None
    return Path(raw)


def _parse_db_url(url: str) -> dict:
    """Parse PostgreSQL connection URL into components."""
    # postgresql://user:pass@host:port/dbname
    from urllib.parse import urlparse

    parsed = urlparse(url)
    return {
        "host": parsed.hostname or "localhost",
        "port": str(parsed.port or 5432),
        "user": parsed.username or "bookkeeper",
        "password": parsed.password or "",
        "dbname": parsed.path.lstrip("/") or "bookkeeper",
    }


def _owner_only(path: Path) -> None:
    """A backup holds the whole ledger: only the account that runs the app
    may read it. Windows ignores the bits; a failure leaves the file as it
    was rather than failing the backup."""
    try:
        os.chmod(path, 0o600)
    except OSError:
        logger.warning("Could not restrict access to backup %s", path.name)


def _create_sqlite_backup(
    db: Session,
    notes: str,
    backup_type: str,
    tag: str | None = None,
    staged: bool = False,
) -> dict:
    """Snapshot the active company's .db file into BACKUP_DIR."""
    src = _sqlite_db_path()
    if src is None or not src.exists():
        return {
            "success": False,
            "error": "Active database is not a file-backed SQLite database",
        }

    filename = _new_backup_filename(tag)
    final = BACKUP_DIR / filename
    filepath = BACKUP_DIR / staging_name(filename) if staged else final

    try:
        # sqlite3's online backup API gives a consistent snapshot even if
        # the app holds open connections (unlike a raw file copy). An
        # encrypted company is copied under its key: the backup is
        # ciphertext, readable with the same key.
        key = (
            company_file.resolve_key() if company_file.is_encrypted_file(src) else None
        )
        with closing(company_file.connect_raw(src, key)) as source, closing(
            company_file.connect_raw(filepath, key)
        ) as dest:
            source.backup(dest)
    except company_file.errors():
        # Exception text can leak paths/internals into the HTTP response
        # (routes surface this error string) — log it, say something generic.
        logger.exception("SQLite backup failed")
        filepath.unlink(missing_ok=True)
        return {"success": False, "error": "SQLite backup failed. Check logs."}

    _owner_only(filepath)
    if staged:
        try:
            os.replace(filepath, final)
        except OSError:
            logger.exception("Could not move the finished backup into place")
            filepath.unlink(missing_ok=True)
            return {"success": False, "error": "SQLite backup failed. Check logs."}
        filepath = final
    file_size = filepath.stat().st_size
    backup = Backup(
        filename=filename,
        file_size=file_size,
        backup_type=backup_type,
        notes=notes,
    )
    db.add(backup)
    db.commit()
    # An install with a firm profile (#1961) keeps a dated copy of the firm
    # directory beside its companies' backups, so whatever carries the
    # backups off this computer carries the firm's sign-ins too. Nothing on
    # an install without one, and never a reason for a backup to fail.
    from app.services import firm_store

    firm_store.copy_to_backups(BACKUP_DIR)

    return {"success": True, "filename": filename, "file_size": file_size}


OTHER_KEY_MESSAGE = (
    "This backup was made under another key (another recovery key, or "
    "another install's secret). Enter the recovery key it was made under "
    "to restore it."
)


def is_encrypted_backup(path: Path | str | None) -> bool:
    """Whether a backup is an encrypted company file. Only a SQLite backup
    (.db) can be one: a Postgres backup is pg_dump's own format, which is
    not SQLite either but is not encrypted, and restoring it needs no key."""
    if path is None or Path(path).suffix != ".db":
        return False
    return company_file.is_encrypted_file(path)


def backup_key_problem(filename: str, recovery_key: str | None = None) -> dict | None:
    """Whether a backup can be opened here: None when it can (plain, or
    encrypted under this company's key, or under the recovery key given),
    else {"code", "message"}. Asked before anything is written."""
    from app.services import company_keyring

    path = backup_path(filename)
    if not is_encrypted_backup(path):
        return None
    key = company_file.resolve_key()
    if key is not None:
        try:
            company_file.verify_key(path, key)
            return None
        except company_file.CompanyFileLocked:
            pass
    if (recovery_key or "").strip():
        try:
            company_keyring.unlock_with_recovery(path, recovery_key)
            return None
        except company_file.CompanyFileLocked:
            return {
                "code": "wrong_recovery_key",
                "message": company_keyring.WRONG_RECOVERY_MESSAGE,
            }
    return {"code": "other_key", "message": OTHER_KEY_MESSAGE}


def _restore_sqlite_backup(
    filepath: Path, safe_name: str, recovery_key: str | None = None
) -> dict:
    """Copy a backup .db over the active company's database file. A backup
    encrypted under another key is opened with the recovery key it was made
    under (#290) and re-keyed, on a staged copy, to this company's key."""
    dest = _sqlite_db_path()
    if dest is None:
        return {
            "success": False,
            "error": "Active database is not a file-backed SQLite database",
        }

    # Close the app's pooled connections first so the live file can be
    # rewritten (SQLite locking; also matters for Windows file semantics).
    import app.database as db_module

    db_module.current_engine().dispose()

    live_encrypted = company_file.is_encrypted_file(dest)
    backup_encrypted = company_file.is_encrypted_file(filepath)
    key = None
    if live_encrypted or backup_encrypted:
        key = company_file.resolve_key()
        if key is None and live_encrypted:
            return {"success": False, "error": company_file.NO_KEY_MESSAGE}
    staged = None
    try:
        source_path = filepath
        if backup_encrypted:
            problem = backup_key_problem(filepath.name, recovery_key)
            if problem is not None:
                return {"success": False, "error": problem["message"], **problem}
            opens_here = key is not None
            if opens_here:
                try:
                    company_file.verify_key(filepath, key)
                except company_file.CompanyFileLocked:
                    opens_here = False
            if not opens_here:
                # another key: a staged copy is brought to this company's
                # key (or made plain, for a plain company); the backup file
                # itself is never changed
                from app.services import company_keyring

                other = company_keyring.key_from_recovery(recovery_key or "")
                staged = BACKUP_DIR / (filepath.name + ".restoring")
                shutil.copy2(filepath, staged)
                if live_encrypted:
                    company_file.rekey(staged, other, key)
                else:
                    company_file.convert(staged, other, encrypt=False)
                source_path = staged
                backup_encrypted = live_encrypted
        if backup_encrypted != live_encrypted:
            if key is None:
                return {"success": False, "error": company_file.NO_KEY_MESSAGE}
            # The books stay in the state they are in: a plain backup
            # restored into an encrypted company arrives encrypted, and
            # the other way around. The backup file itself is never
            # changed — a staged copy is converted and restored from.
            staged = BACKUP_DIR / (filepath.name + ".restoring")
            shutil.copy2(filepath, staged)
            company_file.convert(staged, key, encrypt=live_encrypted)
            source_path = staged
        live_key = key if live_encrypted else None
        # The triggers and views in a backup are whatever its file says they
        # are. Unless they are exactly this build's they are taken out of a
        # staged copy, so they never reach the company's own file; this
        # build's are put in by bring_restored_books_up_to_date.
        from app import db_definitions

        with closing(company_file.connect_raw(source_path, live_key)) as conn:
            as_ours = db_definitions.file_is_this_builds(conn)
        if not as_ours:
            if staged is None:
                staged = BACKUP_DIR / (filepath.name + ".restoring")
                shutil.copy2(filepath, staged)
                source_path = staged
            with closing(company_file.connect_raw(staged, live_key)) as conn:
                db_definitions.strip_file(conn)
        with closing(
            company_file.connect_raw(source_path, live_key)
        ) as source, closing(company_file.connect_raw(dest, live_key)) as target:
            source.backup(target)
    except company_file.errors() + (OSError,):
        # Same shape as _create_sqlite_backup: no exception text in the
        # user-facing error (py/stack-trace-exposure) — details go to logs.
        logger.exception("SQLite restore failed")
        return {"success": False, "error": "SQLite restore failed. Check logs."}
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)

    from app.services import app_icon

    app_icon.forget_company(None)
    return {"success": True, "message": f"Restored from {safe_name}"}


def create_backup(
    db: Session,
    notes: str = None,
    backup_type: str = "manual",
    tag: str = None,
    staged: bool = False,
) -> dict:
    """Create a database backup (pg_dump on Postgres, file snapshot on SQLite),
    named for this company; ``tag`` marks it in the name (PRE_RESTORE_TAG).
    ``staged`` writes it under staging_name() and renames it when it is
    whole (the automatic backup at close, #1538)."""
    if _is_sqlite():
        return _create_sqlite_backup(db, notes, backup_type, tag, staged)

    params = _parse_db_url(DATABASE_URL)
    filename = _new_backup_filename(tag)
    final = BACKUP_DIR / filename
    filepath = BACKUP_DIR / staging_name(filename) if staged else final

    env = {"PGPASSWORD": params["password"]}

    try:
        result = subprocess.run(
            [
                "pg_dump",
                "-h",
                params["host"],
                "-p",
                params["port"],
                "-U",
                params["user"],
                "-F",
                "c",
                "-f",
                str(filepath),
                params["dbname"],
            ],
            env={**dict(__import__("os").environ), **env},
            capture_output=True,
            text=True,
            timeout=300,
        )
        if result.returncode != 0:
            if staged:
                filepath.unlink(missing_ok=True)
            return {"success": False, "error": result.stderr}

        _owner_only(filepath)
        if staged:
            os.replace(filepath, final)
            filepath = final
        file_size = filepath.stat().st_size

        backup = Backup(
            filename=filename,
            file_size=file_size,
            backup_type=backup_type,
            notes=notes,
        )
        db.add(backup)
        db.commit()

        return {"success": True, "filename": filename, "file_size": file_size}

    except subprocess.TimeoutExpired:
        if staged:
            filepath.unlink(missing_ok=True)
        return {"success": False, "error": "Backup timed out"}
    except FileNotFoundError:
        return {
            "success": False,
            "error": "pg_dump not found. Is PostgreSQL client installed?",
        }


def restore_backup(db: Session, filename: str, recovery_key: str | None = None) -> dict:
    """Restore a database from a backup file."""
    # Trust boundary: validate filename as a safe basename BEFORE using it
    # to construct any filesystem path. is_relative_to is the
    # belt-and-suspenders check after.
    safe_name = _safe_backup_filename(filename)
    if safe_name is None:
        return {"success": False, "error": "Invalid filename"}

    # normpath + startswith is the containment guard CodeQL recognizes for
    # py/path-injection (is_relative_to on Path objects is not).
    backup_root = os.path.normpath(str(BACKUP_DIR))
    candidate = os.path.normpath(os.path.join(backup_root, safe_name))
    if not candidate.startswith(backup_root + os.sep):
        return {"success": False, "error": "Invalid filename"}
    filepath = Path(candidate)
    if not filepath.exists():
        return {"success": False, "error": f"Backup file not found: {safe_name}"}

    if _is_sqlite():
        return _restore_sqlite_backup(filepath, safe_name, recovery_key)

    params = _parse_db_url(DATABASE_URL)
    env = {"PGPASSWORD": params["password"]}

    # PostgreSQL drops no table a view reads, and a dump from before the
    # views (#1843) does not know to drop them first; they come back
    # whatever happens to the restore. Books without them would keep no
    # stored figure, so a restore that cannot put them back has failed.
    _set_views_aside()
    result = _pg_restore(params, env, filepath, filename)
    if not _put_views_back() and result["success"]:
        return {"success": False, "error": _NOT_BROUGHT_UP_MESSAGE}
    return result


def _pg_restore(params: dict, env: dict, filepath: Path, filename: str) -> dict:
    try:
        result = subprocess.run(
            [
                "pg_restore",
                "-h",
                params["host"],
                "-p",
                params["port"],
                "-U",
                params["user"],
                "-d",
                params["dbname"],
                "--clean",
                "--if-exists",
                str(filepath),
            ],
            env={**dict(__import__("os").environ), **env},
            capture_output=True,
            text=True,
            timeout=300,
        )
        # pg_restore may return non-zero even on partial success
        if result.returncode != 0 and "error" in result.stderr.lower():
            return {"success": False, "error": result.stderr[:500]}

        from app.services import app_icon

        app_icon.forget_company(None)
        return {"success": True, "message": f"Restored from {filename}"}

    except subprocess.TimeoutExpired:
        return {"success": False, "error": "Restore timed out"}
    except FileNotFoundError:
        return {"success": False, "error": "pg_restore not found"}


_NOT_BROUGHT_UP_MESSAGE = "The restored books could not be brought up to this version."


def _set_views_aside() -> None:
    import app.database as database
    from app import db_definitions

    with database.current_engine().begin() as conn:
        db_definitions.drop(conn)


def _put_views_back() -> bool:
    """The company's views and triggers (app/db_definitions.py), after its
    tables were replaced: made again, whatever the backup brought. False when
    they could not be."""
    import app.database as database
    from app import db_definitions

    try:
        with database.current_engine().begin() as conn:
            db_definitions.install_if_whole(conn, afresh=True)
        return True
    except Exception:
        logger.exception("Could not install the views on the restored books")
        return False


# ---------------------------------------------------------------------------
# A restore keeps the backups' records (2.32.1 gate, NEW-287)
# ---------------------------------------------------------------------------

_RECORD_FIELDS = ("filename", "file_size", "backup_type", "notes", "created_at")


def backup_records() -> list[dict] | None:
    """The backups' records as the books hold them now, read just before a
    restore replaces the books; None when they cannot be read.

    A record describes a file in the backups folder, not the books: a
    backup's record is written after its copy is taken, so no backup holds
    its own record, nor those of the backups made after it. A restore would
    lose them, and this company's own backups would be listed as if they
    had come from another computer. Read in a session of its own, closed
    before the file is replaced: a connection left open across the copy
    would see the old file."""
    import app.database as database

    db = database.SessionLocal()
    try:
        return [
            {field: getattr(row, field) for field in _RECORD_FIELDS}
            for row in db.query(Backup).order_by(Backup.id).all()
        ]
    except Exception:
        logger.exception("Could not read the backups' records before a restore")
        return None
    finally:
        db.close()


# The audit source of a record a restore puts back: the audit log says the
# restore wrote it, not that a backup was made then.
RESTORE_AUDIT_SOURCE = "restore"


def put_back_backup_records(
    records: list[dict] | None, actor: str | None = None
) -> int:
    """After a restore: add to the restored books the records they lack, by
    file name, for backups whose files are still in the folder, as they
    were (made at the same moment). A record the restored books hold is
    kept as it is: records are never changed once written, so it is the
    same backup's own. A file that had no record has none afterwards. Never
    raises: when this fails, those backups are listed by the time in their
    names, and the restore stands. The number of records put back.

    Each record put back is in the audit log, as written by the restore
    (source "restore") and by actor, the administrator who ran it; its
    values carry the moment the backup was made."""
    if not records:
        return 0
    import app.database as database

    db = database.SessionLocal()
    db.info["audit_source"] = RESTORE_AUDIT_SOURCE
    if actor:
        db.info["acting_username"] = actor
    try:
        have = {name for (name,) in db.query(Backup.filename).all()}
        added = 0
        for record in records:
            name = record.get("filename")
            if not name or name in have:
                continue
            path = backup_path(name)
            if path is None or not path.is_file():
                continue  # its file is gone: nothing to describe
            db.add(Backup(**{field: record.get(field) for field in _RECORD_FIELDS}))
            have.add(name)
            added += 1
        db.commit()
        return added
    except Exception:
        logger.exception("Could not put the backups' records back after a restore")
        try:
            db.rollback()
        except Exception:
            pass
        return 0
    finally:
        db.close()


def record_restore_in_restored_books(
    filename: str, actor: str | None = None, safety_backup: str | None = None
) -> bool:
    """After a restore has finished: one RESTORE row in the audit log of
    the restored books, naming the backup, by actor (the administrator who
    ran it), now (round 13, N1).

    The route's own RESTORE row is written before the copy, into the books
    as they were, and so lives on only in the safety backup: the restored
    books never held a word of the restore, and the Audit Log's RESTORE
    filter showed nothing after one. This is written once the books are
    replaced and brought up to date, in a session of its own, the way the
    backups' records are put back. Never raises: when it cannot be
    written, that is logged and the restore stands. True when written."""
    import app.database as database
    from app.services.audit import log_event

    db = None
    try:
        db = database.SessionLocal()
        db.info["audit_source"] = RESTORE_AUDIT_SOURCE
        if actor:
            db.info["acting_username"] = actor
        values = {"filename": filename}
        if safety_backup:
            values["safety_backup"] = safety_backup
        log_event(
            db,
            table_name="backups",
            record_id=0,
            action="RESTORE",
            new_values=values,
            source=RESTORE_AUDIT_SOURCE,
        )
        db.commit()
        return True
    except Exception:
        logger.exception("Could not write the restore into the restored books' log")
        try:
            if db is not None:
                db.rollback()
        except Exception:
            pass
        return False
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass


def list_backup_files() -> list[dict]:
    """List every backup file in the (shared) backup directory, any company."""
    files = []
    candidates = [
        p
        for p in BACKUP_DIR.iterdir()
        if p.is_file() and _safe_backup_filename(p.name) is not None
    ]
    for f in sorted(candidates, key=lambda p: p.name, reverse=True):
        files.append(
            {
                "filename": f.name,
                "file_size": f.stat().st_size,
                "created": datetime.fromtimestamp(f.stat().st_mtime).isoformat(),
                # a backup made before encryption was turned on is plain
                # SQLite (2.24.0 gate, NEW-158): the page says which
                "encrypted": is_encrypted_backup(f),
            }
        )
    return files


# ---------------------------------------------------------------------------
# Whose backup is it? (explore 2.17.3, macbase1 F25)
# ---------------------------------------------------------------------------


def backup_path(filename: str) -> Path | None:
    """The backup's path, validated the same way restore_backup() does."""
    safe_name = _safe_backup_filename(filename)
    if safe_name is None:
        return None
    backup_root = os.path.normpath(str(BACKUP_DIR))
    candidate = os.path.normpath(os.path.join(backup_root, safe_name))
    if not candidate.startswith(backup_root + os.sep):
        return None
    return Path(candidate)


def _key_in_hand(path: Path, recovery_key: str | None = None) -> bytes | None:
    """A key that opens an encrypted backup: this company's, or the one the
    recovery key given derives; None when neither does."""
    key = company_file.resolve_key()
    if key is not None:
        try:
            company_file.verify_key(path, key)
            return key
        except company_file.CompanyFileLocked:
            key = None
    if (recovery_key or "").strip():
        from app.services import company_keyring

        try:
            return company_keyring.unlock_with_recovery(path, recovery_key)
        except company_file.CompanyFileLocked:
            return None
    return None


def read_backup_facts(filename: str, recovery_key: str | None = None) -> dict:
    """What a SQLite backup says about itself: {"company_name", "revision"}
    (either may be None). Opened read-only and immutable, so reading never
    changes the file. Empty for a Postgres dump or anything unreadable. An
    encrypted backup is read with this company's key, or with the recovery
    key given (a backup made on another computer, #1312)."""
    path = backup_path(filename)
    if path is None or path.suffix != ".db" or not path.exists():
        return {}
    facts = {"company_name": None, "revision": None}
    key = None
    if company_file.is_encrypted_file(path):
        key = _key_in_hand(path, recovery_key)
        if key is None:
            return {}  # an encrypted backup with no key in hand: unreadable here
    try:
        with closing(company_file.connect_raw(path, key, readonly=True)) as conn:
            try:
                conn.execute("PRAGMA trusted_schema = OFF")
            except company_file.errors():
                pass  # an older SQLite: it has no such setting
            # read only from tables: a view in a file that is not a company
            # file could run for as long as it likes
            tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            if not {"settings", "alembic_version"} <= tables:
                return {}
            for fact, sql in (
                (
                    "company_name",
                    "SELECT value FROM settings WHERE key = 'company_name'",
                ),
                ("revision", "SELECT version_num FROM alembic_version"),
            ):
                try:
                    row = conn.execute(sql).fetchone()
                except company_file.errors():
                    row = None
                facts[fact] = (row[0] or None) if row else None
    except company_file.errors():
        logger.exception("Could not read backup %s", path.name)
        return {}
    return facts


def _same_name(a: str | None, b: str | None) -> bool:
    return (a or "").strip().casefold() == (b or "").strip().casefold()


def current_company_name(db: Session) -> str:
    from app.models.settings import DEFAULT_SETTINGS
    from app.services.settings_service import get_setting_raw

    return (get_setting_raw(db, "company_name") or "").strip() or DEFAULT_SETTINGS[
        "company_name"
    ]


def _clock_time_in_name(parsed: dict | None) -> str | None:
    """The time stamp in the name of a backup with no record in the books,
    as written ("2026-12-04T22:38:52", no time zone), else None: not known
    (NEW-283). It is the clock time of the computer that made the backup
    (_new_backup_filename), and nothing says which time zone that clock
    kept, so it is never turned into a moment here: read as this computer's
    time it could name a time later than the backup was made. The file's
    own time says when it arrived (a file brought in to restore from), so
    it is never the answer either, nor is a stamp marked as an arrival."""
    if not parsed or (parsed["tag"] or "").startswith(ARRIVED_TAG):
        return None
    try:
        written = datetime.strptime(parsed["stamp"], "%Y%m%d_%H%M%S")
    except (ValueError, TypeError):
        return None
    return written.isoformat()


def list_company_backups(db: Session) -> list[dict]:
    """The open company's backups, newest first.

    The folder holds every company's. This company's are the files named
    for it, plus older anonymous "slowbooks_*" files that are its own: ones
    its backups table lists, or (a SQLite copy) that carry its company name.
    Read from the folder, not only the table: restoring an older backup
    replaces the table too, and the safety copy taken just before it must
    still be listed afterwards."""
    slug = company_slug()
    rows = {b.filename: b for b in db.query(Backup).all()}
    name = current_company_name(db)
    listed = []
    for path in BACKUP_DIR.iterdir():
        filename = path.name
        if not path.is_file() or _safe_backup_filename(filename) is None:
            continue
        parsed = parse_backup_name(filename)
        owner = parsed["slug"] if parsed else None
        if owner == slug:
            mine = True
        elif owner not in (None, LEGACY_SLUG):
            mine = False  # named for another company
        elif filename in rows:
            mine = True
        else:
            mine = filename.endswith(".db") and _same_name(
                read_backup_facts(filename).get("company_name"), name
            )
        if not mine:
            continue
        row = rows.get(filename)
        stat = path.stat()
        pre_restore = bool(parsed and (parsed["tag"] or "").startswith(PRE_RESTORE_TAG))
        # when it was made: the moment its record in these books gives;
        # with no record, only the clock time its name carries (NEW-283)
        created = name_clock = None
        if row is not None and row.created_at is not None:
            stamped = row.created_at
            if stamped.tzinfo is None:  # SQLite's CURRENT_TIMESTAMP is UTC
                stamped = stamped.replace(tzinfo=timezone.utc)
            created = stamped.isoformat()
        else:
            name_clock = _clock_time_in_name(parsed)
        listed.append(
            {
                "id": row.id if row is not None else None,
                # a backup made before encryption was turned on is plain
                # SQLite (2.24.0 gate, NEW-158 / W-25); the page says which
                "encrypted": is_encrypted_backup(path),
                "filename": filename,
                "file_size": stat.st_size,
                "backup_type": (
                    row.backup_type
                    if row is not None
                    else ("pre-restore" if pre_restore else "manual")
                ),
                "notes": (
                    row.notes
                    if row is not None
                    else (
                        "Taken automatically just before a restore"
                        if pre_restore
                        else None
                    )
                ),
                "created_at": created,
                "name_clock_time": name_clock,
                "_sort": (parsed["stamp"] if parsed else "")
                or datetime.fromtimestamp(stat.st_mtime).strftime("%Y%m%d_%H%M%S"),
            }
        )
    listed.sort(key=lambda b: (b["_sort"], b["filename"]), reverse=True)
    for b in listed:
        del b["_sort"]
    return listed


def delete_backup(db: Session, filename: str) -> dict:
    """Delete one of this company's backups: the file, then its record.

    The listing is the system of record for what may be deleted, the way it
    is for download. A file that cannot be removed keeps its record (as the
    automatic pruning leaves it) so the attempt can be made again. Returns
    {"success": True, "filename"} or {"success": False, "error", "status"}.
    """
    path = backup_path(filename)
    if path is None:
        return {"success": False, "error": "Invalid filename", "status": 400}
    listed = {b["filename"] for b in list_company_backups(db)}
    if path.name not in listed or not path.is_file():
        return {"success": False, "error": "Backup file not found", "status": 404}
    try:
        path.unlink()
    except OSError:
        logger.warning("Could not delete backup %s", path.name)
        return {
            "success": False,
            "error": "The backup file could not be deleted.",
            "status": 500,
        }
    row = db.query(Backup).filter(Backup.filename == path.name).first()
    if row is not None:
        db.delete(row)  # the audit hook writes its DELETE event
    else:
        # an older backup the books have no record of: still say who removed it
        from app.services.audit import log_event

        log_event(
            db,
            table_name="backups",
            record_id=0,
            action="DELETE",
            old_values={"filename": path.name},
        )
    db.commit()
    return {"success": True, "filename": path.name}


def other_company(
    db: Session, filename: str, recovery_key: str | None = None
) -> dict | None:
    """None when the backup is this company's (or nothing says otherwise);
    else {"backup_company", "current_company"} naming both. A backup named
    for another company, or carrying another company name in its settings,
    belongs to that company. An encrypted backup made under another key is
    read with the recovery key given, if any."""
    current = current_company_name(db)
    parsed = parse_backup_name(filename)
    stored = read_backup_facts(filename, recovery_key).get("company_name")
    if stored and not _same_name(stored, current):
        return {"backup_company": stored, "current_company": current}
    if parsed and parsed["slug"] not in (company_slug(), LEGACY_SLUG):
        return {"backup_company": stored or parsed["slug"], "current_company": current}
    return None


def _migration_script():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    root = Path(__file__).resolve().parent.parent.parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    return cfg, ScriptDirectory.from_config(cfg)


NEWER_BACKUP_MESSAGE = (
    "This backup was made by a newer version of SlowBooks Pro than this "
    "one, which cannot open it. Update SlowBooks Pro, then restore it."
)


def backup_revision_problem(
    filename: str, recovery_key: str | None = None
) -> str | None:
    """A sentence when this build cannot open the backup's books: a copy
    made by a newer SlowBooks Pro, whose schema this one does not know.
    Restoring it would leave a company file the app refuses to open."""
    revision = read_backup_facts(filename, recovery_key).get("revision")
    if not revision:
        return None
    try:
        _cfg, script = _migration_script()
        known = {rev.revision for rev in script.walk_revisions()}
    except Exception:
        logger.exception("Could not read the migration history")
        return None
    if revision in known:
        return None
    return NEWER_BACKUP_MESSAGE


def backup_file_problem(filename: str, recovery_key: str | None = None) -> dict | None:
    """Every check a chosen file gets (#1312), on a SQLite backup about to be
    restored: the tables a company file has, no triggers but ours, a quick integrity
    check, a migration revision this version opens when it has one. None
    when it passes, for a Postgres dump, and for an encrypted backup no key
    in hand opens (the key check answers that one, and this runs again once
    the recovery key is given); else {"status", "code", "message"}. Read-only, as the
    backup lies, before anything else reads it."""
    from app.services import backup_files

    path = backup_path(filename)
    if path is None or path.suffix != ".db" or not path.exists():
        return None
    key = None
    if company_file.is_encrypted_file(path):
        key = _key_in_hand(path, recovery_key)
        if key is None:
            return None
    try:
        facts = backup_files.inspect(path, key, with_revision=False)
        problem = (
            backup_files.version_problem(facts["revisions"])
            if facts["revisions"]
            else None
        )
    except backup_files.BackupFileRefused as exc:
        problem = exc
    if problem is None:
        return None
    status = 409 if problem.code in ("newer_version", "before_floor") else 400
    return {"status": status, "code": problem.code, "message": str(problem)}


def _postgres_dump_revisions(path: Path) -> list[str] | None:
    """The alembic_version rows a pg_dump custom-format backup holds, read
    with ``pg_restore --data-only --table=alembic_version -f -``: the dump
    is read as a script on stdout and no database is touched. None when it
    cannot be read here (no pg_restore, not a dump)."""
    try:
        result = subprocess.run(
            [
                "pg_restore",
                "--data-only",
                "--table=alembic_version",
                "-f",
                "-",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    revisions, copying = [], False
    for line in result.stdout.splitlines():
        if copying:
            if line == "\\.":
                copying = False
            elif line.strip():
                revisions.append(line.split("\t", 1)[0].strip())
        elif line.startswith("COPY ") and "alembic_version" in line:
            copying = True
        elif line.startswith("INSERT INTO ") and "alembic_version" in line:
            found = re.search(r"VALUES \('([^']+)'\)", line)
            if found:
                revisions.append(found.group(1))
    return revisions


def backup_floor_problem(filename: str, recovery_key: str | None = None) -> str | None:
    """The sentence when a backup holds books from before SlowBooks Pro
    2.29.0, which this build does not migrate (#769); asked before anything
    is written. A SQLite copy is read as it lies (with this company's key,
    or the recovery key given, when it is encrypted); a Postgres dump is
    read by pg_restore without touching a database. None for every other
    backup, and for one that cannot be read here."""
    from app.services import migration_floor

    path = backup_path(filename)
    if path is None or not path.exists():
        return None
    if path.suffix == ".db":
        key = None
        if company_file.is_encrypted_file(path):
            key = company_file.resolve_key()
            if key is not None:
                try:
                    company_file.verify_key(path, key)
                except company_file.CompanyFileLocked:
                    key = None
            if key is None and (recovery_key or "").strip():
                from app.services import company_keyring

                try:
                    key = company_keyring.unlock_with_recovery(path, recovery_key)
                except company_file.CompanyFileLocked:
                    key = None
            if key is None:
                return None
        return migration_floor.file_problem(path, key)
    revisions = _postgres_dump_revisions(path)
    if revisions is None:
        return None
    if migration_floor.is_below_floor(revisions):
        return migration_floor.BELOW_FLOOR_MESSAGE
    return None


def bring_restored_books_up_to_date() -> dict:
    """After a SQLite restore: an older backup is brought to this build's
    schema, the way the desktop app does when it opens a company, so the
    running app can use it straight away. {"success": bool, "error"}."""
    if not _is_sqlite():
        return {"success": True}
    path = _sqlite_db_path()
    if path is None:
        return {"success": True}
    key = company_file.resolve_key() if company_file.is_encrypted_file(path) else None
    try:
        with closing(company_file.connect_raw(path, key)) as conn:
            row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
        current = row[0] if row else None
    except company_file.errors():
        current = None  # no migration history: not a file alembic manages
    try:
        cfg, script = _migration_script()
        if not current or current == script.get_current_head():
            # the backup may have brought none (_restore_sqlite_backup)
            if not _put_views_back():
                return {"success": False, "error": _NOT_BROUGHT_UP_MESSAGE}
            return {"success": True}
        from alembic import command

        cfg.attributes["database_url"] = "sqlite:///" + path.as_posix()
        cfg.attributes["company_file_key"] = key
        from app.services import migration_lock

        with migration_lock.one_at_a_time():
            command.upgrade(cfg, "head")
    except Exception as exc:
        from app.services.migration_floor import CompanyFileRefused

        # from before 2.29.0 (#769), or a newer build's (W-186)
        if isinstance(exc, CompanyFileRefused):
            return {"success": False, "error": str(exc)}
        logger.exception("Could not upgrade the restored books")
        return {
            "success": False,
            "error": _NOT_BROUGHT_UP_MESSAGE,
        }
    import app.database as db_module
    from app.services import app_icon

    db_module.current_engine().dispose()
    app_icon.forget_company(None)
    return {"success": True}
