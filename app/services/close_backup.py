# ============================================================================
# A backup made when the company closes (#1538)
#
# A setting under Settings -> Backups. A company made since 2.33.3 starts
# with it on (start_on, written into its books as they are made); in a
# company that has never had it saved it is off. When it is on, closing the
# company makes one backup of it, in the same fixed backups folder and the
# same way as Create Backup (the SQLite online backup API, or pg_dump on
# PostgreSQL; an encrypted company file is copied under its own key, so the
# copy is encrypted too). The last so many of
# these are kept (5 unless the administrator chose 1 to 30); older ones are
# removed. A backup made by hand is never removed: only a backup whose
# record in the books says "at-close" is, never a file judged by its name.
#
# What "closing" is, edition by edition:
#   - the desktop app: the launcher asks the company's server for it
#     (POST /api/auth/company-closing, with a secret only the launcher and
#     its server child share) before it stops the server, whether the window
#     was closed, the company switched (Switch company / the picker) or the
#     launcher's own Ctrl+C or OK box ended a windowless or Server Edition
#     run. If the launcher dies first (Command-Q on a Mac, End task), the
#     server notices its parent is gone and makes it before it exits.
#   - a server run without the launcher (Docker, a plain uvicorn): the
#     server stopping (the app's shutdown).
#   - on a server serving several companies (#358): every company it opened
#     during the run.
#
# No background thread and no schedule. A failed backup never holds the
# close: it is logged, nothing older is removed, and an administrator sees a
# notice (with the reason) the next time the company opens, until dismissed
# or until a later close makes its backup (the notice only ever describes
# the most recent close).
# ============================================================================

from __future__ import annotations

import hmac
import json
import logging
import os
import secrets
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from app.models.backups import Backup
from app.services import backup_service, company_file

logger = logging.getLogger(__name__)

# The settings rows (key/value, kept out of DEFAULT_SETTINGS so the page's
# Save Settings never carries them: they are saved by their own route,
# which checks them).
SETTING_ON = "backup_at_close"
SETTING_KEEP = "backup_at_close_keep"
SETTING_FAILED = "backup_at_close_failed"

# The recorded marker: the backups table's backup_type. The name's tag is
# for people reading the folder; the rule goes by the record alone.
BACKUP_TYPE = "at-close"
TAG = "at-close"
NOTES = "Made automatically when the company closed"
AUDIT_SOURCE = "automatic backup at close"

DEFAULT_KEEP = 5
KEEP_MIN = 1
KEEP_MAX = 30

# The launcher's ask (desktop_launcher.stop_server): a secret made at each
# launcher start, handed to every server child it starts, sent back in a
# header. A browser, an API token or another program never has it.
CLOSE_SECRET_ENV = "SLOWBOOKS_CLOSE_SECRET"
CLOSE_SECRET_HEADER = "X-SlowBooks-Close"

# A server run with several worker processes (Docker's uvicorn --workers)
# shuts every worker down at once, and each runs the shutdown. The first
# claims the company; a worker of the same server that finds the claim, or
# a backup its sibling finished this long ago, makes none.
STALE_CLAIM_SECONDS = 15 * 60
SIBLING_SECONDS = 60
# Room left on the disk beyond the copy's own size before one is begun.
DISK_MARGIN_BYTES = 16 * 1024 * 1024

# This process's run, to tell its own claim from one an earlier run left.
RUN_ID = secrets.token_hex(8)

KEEP_REFUSAL = (
    f"Keep between {KEEP_MIN} and {KEEP_MAX} automatic backups, as a whole number."
)
NOT_A_FILE = (
    "This company is not kept in a company file, so there is nothing to copy "
    "when it closes."
)
NO_PG_DUMP = (
    "This server keeps the company in PostgreSQL, and pg_dump, the program a "
    "backup of it is made with, is not installed here. Install the PostgreSQL "
    "client tools, or keep making backups with scripts/backup.sh."
)
DISK_FULL = "There was not enough free disk space in the backups folder."
READ_ONLY = "The backups folder could not be written to."
INTERRUPTED = "SlowBooks Pro stopped before the backup was finished."
NO_KEY = (
    "The company file is encrypted and its key was not at hand, so no copy "
    "was made (a copy is never made unencrypted)."
)
COPY_FAILED = "The company file could not be copied; the log says why."
PG_FAILED = "pg_dump could not make it; the server's log has its words."
UNKNOWN = "Something went wrong while it was being made; the log says what."


class SettingRefused(ValueError):
    """A save the route answers with ``str(exc)``; ``status`` is the code."""

    def __init__(self, sentence: str, status: int = 422):
        super().__init__(sentence)
        self.status = status


# ---------------------------------------------------------------------------
# The setting
# ---------------------------------------------------------------------------


def _get(db: Session, key: str) -> str | None:
    from app.services.settings_service import get_setting_raw

    return get_setting_raw(db, key)


def is_on(db: Session) -> bool:
    return (_get(db, SETTING_ON) or "").strip().lower() == "true"


def keep_count(db: Session) -> int:
    try:
        n = int((_get(db, SETTING_KEEP) or "").strip())
    except ValueError:
        return DEFAULT_KEEP
    return n if KEEP_MIN <= n <= KEEP_MAX else DEFAULT_KEEP


def parse_keep(value) -> int:
    """The number to keep as sent, or SettingRefused with the sentence."""
    if isinstance(value, bool):
        raise SettingRefused(KEEP_REFUSAL)
    if isinstance(value, int):
        n = value
    else:
        text = str(value if value is not None else "").strip()
        if not text.isdigit():
            raise SettingRefused(KEEP_REFUSAL)
        n = int(text)
    if not KEEP_MIN <= n <= KEEP_MAX:
        raise SettingRefused(KEEP_REFUSAL)
    return n


def unavailable_reason() -> str | None:
    """None when this company can have the backup at close; else the
    sentence why not. It can whenever Create Backup can: a SQLite company
    file, or PostgreSQL with pg_dump installed (the same pg_dump Create
    Backup runs)."""
    if backup_service._is_sqlite():
        return None if backup_service._sqlite_db_path() is not None else NOT_A_FILE
    return None if shutil.which("pg_dump") else NO_PG_DUMP


def _encrypted() -> bool:
    if not backup_service._is_sqlite():
        return False
    return company_file.is_encrypted_file(backup_service._sqlite_db_path())


def automatic_backups(db: Session) -> list[tuple[Backup, Path]]:
    """This company's automatic backups whose files are in the folder, newest
    first: the rows the books record as made at close, named for this
    company. Nothing else is ever one."""
    slug = backup_service.company_slug()
    found = []
    for row in db.query(Backup).filter(Backup.backup_type == BACKUP_TYPE).all():
        parsed = backup_service.parse_backup_name(row.filename)
        if not parsed or parsed["slug"] != slug:
            continue  # another company's record (a restored backup's)
        path = backup_service.backup_path(row.filename)
        if path is None or not path.is_file():
            continue
        found.append((row, path))

    def _when(item):
        row = item[0]
        made = row.created_at
        if made is None:
            made = datetime.min.replace(tzinfo=timezone.utc)
        elif made.tzinfo is None:  # SQLite's CURRENT_TIMESTAMP is UTC
            made = made.replace(tzinfo=timezone.utc)
        # made in the same second: the later record is the newer one
        return (made, row.id or 0)

    found.sort(key=_when, reverse=True)
    return found


def describe(db: Session, admin: bool) -> dict:
    """What Settings -> Backups shows; the notice only to an administrator."""
    reason = unavailable_reason()
    return {
        "enabled": is_on(db),
        "keep": keep_count(db),
        "default_keep": DEFAULT_KEEP,
        "keep_min": KEEP_MIN,
        "keep_max": KEEP_MAX,
        "available": reason is None,
        "unavailable_reason": reason,
        "encrypted": _encrypted(),
        "postgres": not backup_service._is_sqlite(),
        "kept": len(automatic_backups(db)),
        "notice": notice(db) if admin else None,
    }


def save(db: Session, enabled: bool, keep) -> dict:
    """Turn it on or off and set how many to keep. Turning it on where it
    cannot work is refused with the reason; turning it off never is."""
    from app.services.settings_service import set_setting

    n = parse_keep(keep if keep is not None else keep_count(db))
    if enabled:
        reason = unavailable_reason()
        if reason:
            raise SettingRefused(reason, status=409)
    set_setting(db, SETTING_ON, "true" if enabled else "false")
    set_setting(db, SETTING_KEEP, str(n))
    db.commit()
    return {"enabled": bool(enabled), "keep": n}


def start_on(db: Session) -> bool:
    """A company being made starts with the backup at close on (#1708). Only
    the code that makes a company's books calls this, before they are used:
    the setting is written, so what no setting means (off) stays the same
    for every company that already exists. Not written where it could not
    work (PostgreSQL with no pg_dump here), which would only put up a notice
    after every close. The caller commits."""
    from app.models.settings import Settings

    if db.query(Settings.key).filter(Settings.key == SETTING_ON).first():
        return False
    # the new company's own engine: this process may be on another database
    if db.get_bind().dialect.name != "sqlite" and not shutil.which("pg_dump"):
        return False
    db.add(Settings(key=SETTING_ON, value="true"))
    return True


# ---------------------------------------------------------------------------
# The notice an administrator sees after a backup at close did not happen
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _record_failure(db: Session, reason: str, when: str | None = None) -> None:
    """Keep the reason for the notice; never raises (the close goes on)."""
    from app.services.settings_service import set_setting

    logger.warning("The automatic backup at close was not made: %s", reason)
    print(f"Automatic backup at close: not made. {reason}")
    try:
        db.rollback()
        set_setting(
            db, SETTING_FAILED, json.dumps({"at": when or _now_iso(), "reason": reason})
        )
        db.commit()
    except Exception:
        logger.exception("Could not keep the reason the backup at close failed")
        try:
            db.rollback()
        except Exception:
            pass


def _clear_failure(db: Session) -> None:
    """This close is making its backup: an earlier close's failure no
    longer describes the last close, so its record goes (round 13, K2: the
    notice said the backup was not made when the company "last closed" after
    a later close had made one). Cleared before the copy is made, so the
    copy does not carry it either; a failure from here on records its own
    reason, and a close cut off part-way leaves its claim, which the notice
    reads. Never raises (the close goes on)."""
    from app.services.settings_service import set_setting

    try:
        if not (_get(db, SETTING_FAILED) or ""):
            return
        set_setting(db, SETTING_FAILED, "")
        db.commit()
    except Exception:
        logger.exception("Could not clear an earlier backup-at-close failure")
        try:
            db.rollback()
        except Exception:
            pass


def notice(db: Session) -> dict | None:
    """{"at", "reason"} for the last backup at close that was not made and
    not yet dismissed, else None. A claim left in the folder by a close that
    was cut off (the app stopped part-way) counts as one too."""
    raw = _get(db, SETTING_FAILED) or ""
    kept = None
    if raw:
        try:
            data = json.loads(raw)
            if isinstance(data, dict) and data.get("reason"):
                kept = {"at": data.get("at"), "reason": str(data["reason"])}
        except ValueError:
            kept = None
    left = _leftover_claim(backup_service.BACKUP_DIR, backup_service.company_slug())
    if left is not None and (
        kept is None or str(left.get("started")) > str(kept["at"])
    ):
        return {"at": left.get("started"), "reason": INTERRUPTED}
    return kept


def dismiss(db: Session) -> None:
    from app.services.settings_service import set_setting

    set_setting(db, SETTING_FAILED, "")
    db.commit()
    folder, slug = backup_service.BACKUP_DIR, backup_service.company_slug()
    if _leftover_claim(folder, slug) is not None:
        try:
            _claim_path(folder, slug).unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not remove a stale backup-at-close claim")


# ---------------------------------------------------------------------------
# The claim: one backup per close, whichever of several closes comes first
# ---------------------------------------------------------------------------


def _desktop() -> bool:
    """A server the desktop launcher started is one process (no workers)."""
    return os.environ.get("SLOWBOOKS_DESKTOP") == "1"


def _claim_path(folder: Path, slug: str) -> Path:
    return folder / f".at-close-{slug}.claim"


def _state_path(folder: Path, slug: str) -> Path:
    return folder / f".at-close-{slug}.last"


def _me() -> dict:
    return {
        "run": RUN_ID,
        "pid": os.getpid(),
        "ppid": os.getppid(),
        "started": _now_iso(),
    }


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _age_seconds(iso) -> float:
    try:
        then = datetime.fromisoformat(str(iso))
    except (TypeError, ValueError):
        return float("inf")
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - then).total_seconds()


def _sibling(entry: dict, stamp_key: str, seconds: float) -> bool:
    """Written by another worker of this same server, within ``seconds``.
    Never on the desktop, whose server is one process."""
    return (
        not _desktop()
        and bool(entry)
        and entry.get("run") != RUN_ID
        and entry.get("ppid") == os.getppid()
        and _age_seconds(entry.get(stamp_key)) < seconds
    )


def _leftover_claim(folder: Path, slug: str) -> dict | None:
    """A claim no close is working under now: one an earlier run left when it
    was stopped part-way."""
    path = _claim_path(folder, slug)
    if not path.exists():
        return None
    held = _read_json(path)
    if held.get("run") == RUN_ID or _sibling(held, "started", STALE_CLAIM_SECONDS):
        return None
    return held or {"started": None}


def _claim(db: Session, folder: Path, slug: str) -> tuple[str, str | None]:
    """("claimed", None), ("skip", why) or ("failed", reason)."""
    path = _claim_path(folder, slug)
    for _attempt in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            held = _read_json(path)
            if _sibling(held, "started", STALE_CLAIM_SECONDS):
                return "skip", "another worker of this server is making it"
            # left by a close that was cut off: say so, then take it over
            _record_failure(db, INTERRUPTED, when=held.get("started"))
            try:
                path.unlink()
            except OSError:
                return "failed", READ_ONLY
            continue
        except OSError:
            return "failed", READ_ONLY
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(_me(), fh)
        except OSError:
            path.unlink(missing_ok=True)
            return "failed", DISK_FULL
        if _sibling(_read_json(_state_path(folder, slug)), "finished", SIBLING_SECONDS):
            _release(folder, slug)
            return "skip", "another worker of this server made it a moment ago"
        return "claimed", None
    return "skip", "another close claimed it"


def _release(folder: Path, slug: str) -> None:
    try:
        _claim_path(folder, slug).unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not remove the backup-at-close claim")


def _note_finished(folder: Path, slug: str, filename: str) -> None:
    entry = _me()
    entry["finished"] = entry.pop("started")
    entry["filename"] = filename
    try:
        _state_path(folder, slug).write_text(json.dumps(entry), encoding="utf-8")
    except OSError:
        pass  # only the workers' de-duplication reads it


def _sweep_partials(folder: Path, slug: str) -> None:
    """Copies an earlier close was cut off in the middle of (never listed)."""
    for leftover in folder.glob(f".{slug}_*-{TAG}*.partial"):
        try:
            leftover.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Making one
# ---------------------------------------------------------------------------


def _precheck(folder: Path) -> str | None:
    """A reason no copy can be made, found before one is begun."""
    if not os.access(folder, os.W_OK):
        return READ_ONLY
    if not backup_service._is_sqlite():
        return None
    src = backup_service._sqlite_db_path()
    if src is None or not src.exists():
        return NOT_A_FILE
    if company_file.is_encrypted_file(src) and company_file.resolve_key() is None:
        return NO_KEY
    try:
        free = shutil.disk_usage(folder).free
        size = src.stat().st_size
    except OSError:
        return None
    if free < size + DISK_MARGIN_BYTES:
        return DISK_FULL
    return None


def _why_it_failed(folder: Path) -> str:
    if not backup_service._is_sqlite():
        return PG_FAILED
    return _precheck(folder) or COPY_FAILED


def prune(db: Session, keep: int) -> list[str]:
    """Remove this company's automatic backups beyond the newest ``keep``:
    the file, then its record. A file that cannot be removed keeps its
    record (and is tried again at the next close)."""
    removed = []
    for row, path in automatic_backups(db)[keep:]:
        try:
            path.unlink()
        except OSError:
            logger.warning("Could not remove the older automatic backup %s", path.name)
            continue
        db.delete(row)
        removed.append(row.filename)
    if removed:
        db.commit()
    return removed


def make_at_close_backup(db: Session) -> dict:
    """The backup at close for the company ``db`` is in. Never raises:
    {"made": name, "removed": [...]}, {"skipped": why} or {"failed": reason}."""
    try:
        if not is_on(db):
            return {"skipped": "off"}
    except Exception:
        logger.exception("Could not read the backup-at-close setting")
        return {"skipped": "the setting could not be read"}
    reason = unavailable_reason()
    if reason:
        _record_failure(db, reason)
        return {"failed": reason}
    folder = backup_service.BACKUP_DIR
    try:
        slug = backup_service.company_slug()
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        _record_failure(db, READ_ONLY)
        return {"failed": READ_ONLY}
    state, why = _claim(db, folder, slug)
    if state == "skip":
        return {"skipped": why}
    if state == "failed":
        _record_failure(db, why)
        return {"failed": why}
    try:
        problem = _precheck(folder)
        if problem:
            _record_failure(db, problem)
            return {"failed": problem}
        _clear_failure(db)
        _sweep_partials(folder, slug)
        result = backup_service.create_backup(
            db, notes=NOTES, backup_type=BACKUP_TYPE, tag=TAG, staged=True
        )
        if not result.get("success"):
            if result.get("error"):
                logger.warning("backup at close: %s", result["error"])
            reason = _why_it_failed(folder)
            _record_failure(db, reason)
            return {"failed": reason}
        filename = result["filename"]
        _note_finished(folder, slug, filename)
        # nothing older goes unless this one was made
        removed = prune(db, keep_count(db))
        print(
            f"Automatic backup at close: made {filename}"
            + (f", removed {len(removed)} older" if removed else "")
        )
        return {"made": filename, "removed": removed}
    except Exception:
        logger.exception("The automatic backup at close failed")
        _record_failure(db, UNKNOWN)
        return {"failed": UNKNOWN}
    finally:
        _release(folder, slug)


# ---------------------------------------------------------------------------
# The close, once per company per process
# ---------------------------------------------------------------------------

_guard = threading.Lock()
_done: set = set()


def close_secret_matches(headers) -> bool:
    expected = os.environ.get(CLOSE_SECRET_ENV) or ""
    if len(expected) < 32:
        return False
    given = headers.get(CLOSE_SECRET_HEADER) or ""
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def _companies_open() -> list:
    """The company the server was started for (None), then every other one a
    Server Edition server opened during this run."""
    from app import database

    from app.services import firm_window

    with database._company_engines_lock:
        others = sorted(database._company_engines)
    if firm_window.on():
        # the window on a firm's install starts on a file that is no
        # company (app/services/firm_window.py): nothing of it to back up
        return others
    return [None] + others


def _close_one(filename) -> dict:
    from app import database

    with database.use_company(filename):
        db = database.SessionLocal()
        db.info["audit_source"] = AUDIT_SOURCE
        try:
            out = make_at_close_backup(db)
        finally:
            db.close()
    return {"company": filename or "", **out}


def run_at_close() -> list[dict]:
    """Make the backup at close for every company this process has open, at
    most once each in the life of the process, whoever asks first (the
    launcher, the shutdown, the parent watcher). A second ask while one runs
    returns at once."""
    if not _guard.acquire(blocking=False):
        return []
    try:
        results = []
        for filename in _companies_open():
            if filename in _done:
                continue
            _done.add(filename)
            try:
                results.append(_close_one(filename))
            except Exception:
                logger.exception("The automatic backup at close failed")
        return results
    finally:
        _guard.release()


def forget_closes() -> None:
    """Tests: each case closes afresh."""
    _done.clear()
