# ============================================================================
# A backup file the person chose (#1312): opened as a new company on the
# first screen, or brought into the backups folder to restore from in
# Settings.
#
# Before this, a backup could only be restored on the computer that made it:
# nothing in the app took a file from anywhere else.
#
# The chosen file is untrusted input. In order:
#   1. It must be a regular file (not a folder, a link or a device) and no
#      larger than BACKUP_FILE_MAX_BYTES.
#   2. It is copied into the data folder, and every later step works on that
#      copy, never on the file the person chose.
#   3. Its first bytes are checked before anything opens it as a database: a
#      plain SQLite file, or one that could be an encrypted company file.
#   4. Only then is it opened, read-only and immutable, with the schema
#      untrusted, and read with plain SELECTs: the tables a company file has,
#      no triggers, a quick integrity check, its company name and migration
#      revision. It is never attached to a live database.
# ============================================================================

from __future__ import annotations

import logging
import os
import re
import secrets
import stat
import unicodedata
from contextlib import closing
from datetime import datetime
from pathlib import Path

from app.services import company_file

logger = logging.getLogger(__name__)

# A company backup is the whole ledger, attachments included. No real one
# comes near this; a file larger than it is refused before it is copied.
BACKUP_FILE_MAX_BYTES = 1024 * 1024 * 1024

# An encrypted company file has no header of its own: SQLCipher writes a
# random salt where SQLite writes "SQLite format 3". It is whole pages,
# though, and never smaller than a few of them.
_ENCRYPTED_MIN_BYTES = 4096
_PAGE_MULTIPLE = 512

# Tables every SlowBooks Pro company file has.
_COMPANY_TABLES = frozenset({"settings", "alembic_version", "accounts", "users"})

NOT_A_BACKUP_MESSAGE = (
    "This file is not a SlowBooks Pro company backup. Nothing was changed."
)
NOT_A_FILE_MESSAGE = (
    "Choose the backup file itself, not a folder or a shortcut to it. "
    "Nothing was changed."
)
TOO_LARGE_MESSAGE = (
    f"This file is larger than {BACKUP_FILE_MAX_BYTES // (1024 * 1024 * 1024)} GB, "
    "more than any company backup. Nothing was changed."
)
UNREADABLE_MESSAGE = "This file could not be read. Nothing was changed."
NEEDS_KEY_MESSAGE = (
    "This file is encrypted, or it is not a SlowBooks Pro company backup. If "
    "it is an encrypted backup, enter the recovery key it was made under to "
    "open it."
)
WRONG_KEY_MESSAGE = (
    "That recovery key does not open this file. If the key is right, the file "
    "is not a SlowBooks Pro company backup. Nothing was changed."
)
NOT_UPDATED_MESSAGE = (
    "This backup could not be brought up to this version of SlowBooks Pro. "
    "Nothing was changed."
)


class BackupFileRefused(Exception):
    """A chosen file that is not opened. ``str(exc)`` is the sentence;
    ``code`` says which refusal it is."""

    def __init__(self, message: str, code: str = "not_a_backup"):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------------------
# Bringing the file in
# ---------------------------------------------------------------------------


def header_kind(head: bytes, size: int) -> str | None:
    """ "plain" for a SQLite file, "encrypted" for a file that could be an
    encrypted company file, None for anything else. Read from the first
    bytes and the size only: nothing opens the file as a database."""
    if size < len(company_file.SQLITE_HEADER):
        return None
    if head.startswith(company_file.SQLITE_HEADER):
        return "plain"
    if size >= _ENCRYPTED_MIN_BYTES and size % _PAGE_MULTIPLE == 0:
        return "encrypted"
    return None


def staged_kind(path: Path) -> str:
    """header_kind of a file already copied into the data folder; refuses
    anything else."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            head = fh.read(len(company_file.SQLITE_HEADER))
    except OSError as exc:
        raise BackupFileRefused(UNREADABLE_MESSAGE, "unreadable") from exc
    kind = header_kind(head, size)
    if kind is None:
        raise BackupFileRefused(NOT_A_BACKUP_MESSAGE)
    return kind


def _new_file(dest: Path):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    return os.fdopen(os.open(dest, flags, 0o600), "wb")


def claim(target: Path) -> bool:
    """Take ``target`` as a new, empty file, so a file moved there next
    never replaces one that something else made meanwhile; False when the
    name is taken. ``os.replace`` over the claimed file then puts the
    staged copy in its place."""
    try:
        _new_file(target).close()
    except FileExistsError:
        return False
    return True


def copy_in(src: Path | str, dest: Path, max_bytes: int | None = None) -> str:
    """Copy a chosen file to ``dest`` (a new file in the data folder) and
    return its header_kind. Refused, with nothing left at ``dest``: a link,
    a folder, a device, a file over ``max_bytes``, one whose first bytes are
    not a company file's."""
    if max_bytes is None:
        max_bytes = BACKUP_FILE_MAX_BYTES
    src = Path(src)
    try:
        st = os.lstat(src)
    except OSError as exc:
        raise BackupFileRefused(UNREADABLE_MESSAGE, "unreadable") from exc
    if not stat.S_ISREG(st.st_mode):
        raise BackupFileRefused(NOT_A_FILE_MESSAGE, "not_a_file")
    if st.st_size > max_bytes:
        raise BackupFileRefused(TOO_LARGE_MESSAGE, "too_large")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(src, flags)
    except OSError as exc:
        raise BackupFileRefused(UNREADABLE_MESSAGE, "unreadable") from exc
    created = False
    try:
        with os.fdopen(fd, "rb") as fh:
            if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                raise BackupFileRefused(NOT_A_FILE_MESSAGE, "not_a_file")
            head = fh.read(len(company_file.SQLITE_HEADER))
            if header_kind(head, st.st_size) is None:
                raise BackupFileRefused(NOT_A_BACKUP_MESSAGE)
            with _new_file(dest) as out:
                created = True
                out.write(head)
                written = len(head)
                while True:
                    chunk = fh.read(1024 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > max_bytes:
                        raise BackupFileRefused(TOO_LARGE_MESSAGE, "too_large")
                    out.write(chunk)
    except BackupFileRefused:
        if created:
            dest.unlink(missing_ok=True)
        raise
    except OSError as exc:
        if created:
            dest.unlink(missing_ok=True)
        raise BackupFileRefused(UNREADABLE_MESSAGE, "unreadable") from exc
    # the file may have changed while it was copied: the copy is what counts
    return staged_kind(dest)


# ---------------------------------------------------------------------------
# Reading it
# ---------------------------------------------------------------------------


def key_for(path: Path, recovery_key: str = "") -> tuple[bytes | None, bool]:
    """The key that opens a staged copy: (None, False) for a plain file;
    (key, False) for one this install's own key opens; (key, True) for one
    the recovery key given opens. Refused when no key in hand opens it."""
    if not company_file.is_encrypted_file(path):
        return None, False
    if not company_file.available():
        raise BackupFileRefused(company_file.UNAVAILABLE_MESSAGE, "unavailable")
    key = company_file.resolve_key()
    if key is not None:
        try:
            company_file.verify_key(path, key)
            return key, False
        except company_file.CompanyFileLocked:
            pass
    if (recovery_key or "").strip():
        from app.services import company_keyring

        try:
            return company_keyring.unlock_with_recovery(path, recovery_key), True
        except company_file.CompanyFileLocked as exc:
            raise BackupFileRefused(WRONG_KEY_MESSAGE, "wrong_recovery_key") from exc
    raise BackupFileRefused(NEEDS_KEY_MESSAGE, "needs_key")


# the names SlowBooks Pro gives its own views and triggers
_OWN_NAME = re.compile(r"sbp_[a-z0-9_]+")


def inspect(
    path: Path, key: bytes | None = None, *, with_revision: bool = True
) -> dict:
    """What a staged copy says about itself: {"company_name", "revisions"}.
    Opened read-only and immutable with the schema untrusted; refused when it
    is not a SlowBooks Pro company file. ``with_revision=False`` (a restore of
    a file in the backups folder, which a restore before #1312 took with no
    migration revision) lets alembic_version be missing or empty; every
    other check stays."""
    required = (
        _COMPANY_TABLES if with_revision else _COMPANY_TABLES - {"alembic_version"}
    )
    try:
        with closing(company_file.connect_raw(path, key, readonly=True)) as conn:
            try:
                conn.execute("PRAGMA trusted_schema = OFF")
            except company_file.errors():
                pass  # an older SQLite: it has no such setting
            objects = conn.execute("SELECT type, name FROM sqlite_master").fetchall()
            tables = {name for kind, name in objects if kind == "table"}
            # A trigger runs when the app writes. The only ones SlowBooks Pro
            # makes are named sbp_ (app/db_triggers.py): a file with any
            # other is not its own. The name proves nothing about what one
            # does, so those a file brings are never kept: a restore and an
            # open both take them out before anything is written and put this
            # build's in (backup_service._restore_sqlite_backup,
            # migrations/env.py).
            if any(
                kind == "trigger" and not _OWN_NAME.fullmatch(name)
                for kind, name in objects
            ):
                raise BackupFileRefused(NOT_A_BACKUP_MESSAGE)
            # and a table or an index by such a name would be in their way
            if any(
                kind in ("table", "index") and name.lower().startswith("sbp_")
                for kind, name in objects
            ):
                raise BackupFileRefused(NOT_A_BACKUP_MESSAGE)
            if not required <= tables:
                raise BackupFileRefused(NOT_A_BACKUP_MESSAGE)
            checked = conn.execute("PRAGMA quick_check").fetchone()
            if not checked or checked[0] != "ok":
                raise BackupFileRefused(NOT_A_BACKUP_MESSAGE)
            row = conn.execute(
                "SELECT value FROM settings WHERE key = 'company_name'"
            ).fetchone()
            revisions = (
                [
                    r[0]
                    for r in conn.execute("SELECT version_num FROM alembic_version")
                    if r[0]
                ]
                if "alembic_version" in tables
                else []
            )
    except BackupFileRefused:
        raise
    except company_file.CompanyFileLocked as exc:
        raise BackupFileRefused(NEEDS_KEY_MESSAGE, "needs_key") from exc
    except company_file.errors() + (OSError,) as exc:
        raise BackupFileRefused(NOT_A_BACKUP_MESSAGE) from exc
    if with_revision and not revisions:
        raise BackupFileRefused(NOT_A_BACKUP_MESSAGE)
    name = row[0] if row and isinstance(row[0], str) else ""
    return {"company_name": name.strip(), "revisions": revisions}


def version_problem(revisions: list[str]) -> BackupFileRefused | None:
    """The restore's own refusals: a backup made by a newer version, or
    books from before the oldest this version migrates."""
    from app.services import migration_floor
    from app.services.backup_service import NEWER_BACKUP_MESSAGE

    if migration_floor.is_from_newer(revisions):
        return BackupFileRefused(NEWER_BACKUP_MESSAGE, "newer_version")
    if migration_floor.is_below_floor(revisions):
        return BackupFileRefused(migration_floor.BELOW_FLOOR_MESSAGE, "before_floor")
    return None


def check(path: Path, recovery_key: str = "") -> tuple[dict, bytes | None, bool]:
    """Every check on a staged copy: its header, its key, its tables, its
    version. Returns (facts, key, opened_with_recovery_key)."""
    staged_kind(path)
    key, with_recovery = key_for(path, recovery_key)
    facts = inspect(path, key)
    problem = version_problem(facts["revisions"])
    if problem is not None:
        raise problem
    return facts, key, with_recovery


# ---------------------------------------------------------------------------
# Settings > Backups: a name the list recognizes for this company
# ---------------------------------------------------------------------------

_STAMP_RE = re.compile(r"(?<!\d)(\d{8}_\d{6})(?!\d)(-arrived)?")
# The mark after the time stamp of a file whose own name had none: the
# stamp is then when it arrived, not when the backup was made, and the list
# says the time it was made is not known (NEW-283).
ARRIVED_TAG = "arrived"


def restore_name(original: str, slug: str, folder: Path) -> str:
    """The name a chosen file takes in the backups folder: this company's
    part, the time stamp from the file's own name when it has one (a name a
    download gave " (1)" keeps it too), else now marked "-arrived"; "-2"
    and up when that name is taken."""
    stamp = None
    arrived = False
    found = _STAMP_RE.search(os.path.basename(str(original or "")))
    if found:
        try:
            datetime.strptime(found.group(1), "%Y%m%d_%H%M%S")
            stamp = found.group(1)
            arrived = bool(found.group(2))  # brought in before, still undated
        except ValueError:
            stamp = None
    if stamp is None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        arrived = True
    base = f"{slug}_{stamp}" + (f"-{ARRIVED_TAG}" if arrived else "")
    name = f"{base}.db"
    n = 2
    while (folder / name).exists():
        name = f"{base}-{n}.db"
        n += 1
    return name


def staging_path(folder: Path, suffix: str = ".part") -> Path:
    """A new file name in ``folder`` that no list shows (it starts with a
    dot) and nothing else uses."""
    return folder / f".incoming-{secrets.token_hex(8)}{suffix}"


# ---------------------------------------------------------------------------
# The first screen: a backup opened as a new company
# ---------------------------------------------------------------------------


# The longest company name the list takes from a backup file.
_NAME_MAX_CHARS = 100


def clean_name(stored: str) -> str:
    """The company name a backup file states, fit for the company list: no
    control characters, runs of spaces made one, at most _NAME_MAX_CHARS
    characters; "Company" when nothing is left."""
    kept = "".join(
        " " if unicodedata.category(ch).startswith("C") else ch
        for ch in str(stored or "")
    )
    kept = " ".join(kept.split())[:_NAME_MAX_CHARS].strip()
    return kept or "Company"


def _free_name(stored: str, manifest: dict, folder: Path) -> tuple[str, str]:
    """(company name, file name) for a backup's company that no company on
    the list has: the stored name when it is free, else "<name> (2)" and
    up, so the two can be told apart."""
    from app.services.company_service import company_filename_for

    stored = clean_name(stored)
    stem = (company_filename_for(stored) or "company.db")[: -len(".db")]
    stem = stem[:56].rstrip("-") or "company"
    names = {(c.get("name") or "").strip().casefold() for c in manifest["companies"]}
    files = {c.get("file") or "" for c in manifest["companies"]}
    n = 1
    while True:
        name = stored if n == 1 else f"{stored} ({n})"
        filename = f"{stem}.db" if n == 1 else f"{stem}-{n}.db"
        if (
            name.casefold() not in names
            and filename not in files
            and not (folder / filename).exists()
            and not (folder / (filename + ".keyring")).exists()
        ):
            return name, filename
        n += 1


def _needs_migrating(revisions: list[str]) -> bool:
    """Whether a file at these revisions has migrations still to run here."""
    from app.services.backup_service import _migration_script

    return set(revisions) != set(_migration_script()[1].get_heads())


def _bring_up_to_date(path: Path, key: bytes | None) -> None:
    """Migrate a company file to this version, as opening it does."""
    from alembic import command

    from app.services.backup_service import _migration_script

    url = "sqlite:///" + path.as_posix()
    # migrations/env.py imports app.database, whose engine binds to
    # DATABASE_URL on import: in the launcher, make that this file
    os.environ.setdefault("DATABASE_URL", url)
    cfg, _script = _migration_script()
    cfg.attributes["database_url"] = url
    cfg.attributes["company_file_key"] = key
    from app.services import migration_lock

    with migration_lock.one_at_a_time():
        command.upgrade(cfg, "head")


def _new_identity(path: Path, key: bytes | None) -> None:
    """Give a company opened from a backup an id and a restore mark of its
    own. The backup carries the original company's, and a sign-in records
    them: with the original's, a sign-in to the original company that was
    never signed out would pass as a sign-in to this one."""
    from app.services import auth

    with closing(company_file.connect_raw(path, key)) as conn:
        for setting in (auth.COMPANY_SESSION_SETTING, auth.RESTORE_MARK_SETTING):
            conn.execute("DELETE FROM settings WHERE key = ?", (setting,))
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?)",
                (setting, secrets.token_hex(16)),
            )
        conn.commit()


def _remove_company_files(path: Path) -> None:
    for extra in ("", "-wal", "-shm", "-journal", ".keyring"):
        Path(str(path) + extra).unlink(missing_ok=True)


def add_company_from_backup(
    src: Path | str, recovery_key: str = "", on_progress=None
) -> dict:
    """Open a backup file as a new company on the list (#1312).

    Returns {"success": True, "name", "file", "encrypted", "key",
    "recovery_key"}, where ``key`` (bytes, for the launcher only) opens the
    new file and ``recovery_key`` is the one it was opened with, if any; or
    {"success": False, "error", "code"} with nothing changed.

    The new company file is the backup as it was made: an encrypted backup
    stays encrypted under the same key, so the same recovery key opens it,
    and no decrypted copy is written anywhere. A keyring with no sign-ins in
    it goes beside it; each administrator's sign-in is added the first time
    they sign in. ``on_progress(text)`` is told when the migrations that
    bring it up to this version start, for the first screen's status line;
    a backup already at this version runs none and is told nothing.

    The recovery key's date is not in the backup (it was in the keyring
    beside the original), so the new keyring records none and says the key
    came with the backup: dating it by this open would be a wrong date."""
    from app.services import company_keyring, company_service

    folder = company_service.companies_dir()
    folder.mkdir(parents=True, exist_ok=True)
    staged = staging_path(folder, ".db")
    final: Path | None = None
    try:
        copy_in(src, staged)
        facts, key, with_recovery = check(staged, recovery_key)
        root = os.path.normpath(str(folder))
        for _attempt in range(20):
            manifest = company_service._read_manifest()
            name, filename = _free_name(facts["company_name"], manifest, folder)
            safe = company_service.safe_company_filename(filename)
            if safe is None:
                raise BackupFileRefused(NOT_A_BACKUP_MESSAGE)
            candidate = os.path.normpath(os.path.join(root, safe))
            if not candidate.startswith(root + os.sep):
                raise BackupFileRefused(NOT_A_BACKUP_MESSAGE)
            # never over a file already there, one made a moment ago included
            if claim(Path(candidate)):
                final = Path(candidate)
                break
        else:
            raise BackupFileRefused(UNREADABLE_MESSAGE, "unreadable")
        os.replace(staged, final)
        if on_progress is not None and _needs_migrating(facts["revisions"]):
            try:
                on_progress("Bringing the backup up to this version")
            except Exception:
                pass  # the status line is a courtesy
        try:
            _bring_up_to_date(final, key)
        except Exception as exc:
            logger.exception("Could not bring an opened backup up to date")
            from app.services.migration_floor import CompanyFileRefused

            message = (
                str(exc) if isinstance(exc, CompanyFileRefused) else NOT_UPDATED_MESSAGE
            )
            raise BackupFileRefused(message, "not_updated") from exc
        _new_identity(final, key)
        if with_recovery:
            ring = company_keyring.new_ring(key, company_name=name)
            ring["recovery_made_at"] = None
            ring["recovery_from_backup"] = True
            company_keyring.save(final, ring)
        manifest = company_service._read_manifest()
        manifest["companies"].append({"name": name, "file": safe})
        company_service._write_manifest(manifest)
    except BackupFileRefused as exc:
        if final is not None:
            _remove_company_files(final)
        return {"success": False, "error": str(exc), "code": exc.code}
    except Exception:
        # whatever stopped it, the new company file does not stay half added
        logger.exception("Could not open a backup as a new company")
        if final is not None:
            _remove_company_files(final)
        return {"success": False, "error": UNREADABLE_MESSAGE, "code": "unreadable"}
    finally:
        _remove_company_files(staged)
    logger.info("a backup was opened as the new company file %s", safe)
    return {
        "success": True,
        "name": name,
        "file": safe,
        "encrypted": key is not None,
        "key": key,
        "recovery_key": (recovery_key or "").strip() if with_recovery else "",
    }
