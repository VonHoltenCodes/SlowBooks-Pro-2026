# ============================================================================
# The firm directory: an install's firm profile and its staff (#1961).
#
# A bookkeeping or accounting firm keeps many client companies on one
# install. Users used to live in each company file alone, so five people on
# a hundred companies were five hundred entries, and the sign-in screen of a
# served host listed every client by name before anyone had signed in.
#
# With a firm profile the install keeps ONE directory outside every company
# file: the firm's name and, for each person, the username, display name,
# role, active flag, password hash and failed sign-in counts. It is the
# authority for who the firm's staff are and for their password. A company
# file keeps a `users` row per person with auth_source='firm' and no
# password of its own (app/services/firm_users.py): that row says what the
# person's role is in that company, and whether they are in it at all.
#
# The directory is one JSON file in the install's data folder, written
# whole through a temporary file and moved into place, readable by the
# account that runs SlowBooks Pro only (mode 600 where the system has
# modes; on Windows the data folder's own access list, which the Server
# Edition install narrows to SYSTEM and Administrators). It holds argon2
# hashes, as a company file's users table does, never a password.
#
# Only an install of SQLite company files has one (the desktop app and the
# Windows Server Edition). A PostgreSQL server ignores any such file.
#
# Nothing here reads a request or a session: app/routes/firm.py does.
# ============================================================================

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from app.config import DATABASE_URL

logger = logging.getLogger(__name__)

VERSION = 1
FILE_NAME = "firm.json"
PREVIOUS_FILE_NAME = "firm.json.bak"
AUDIT_FILE_NAME = "firm-audit.log"
# the copies put beside the company backups: firm-directory-<stamp>.json
BACKUP_PREFIX = "firm-directory-"
BACKUP_KEEP = 10

# Ten wrong passwords from one address lock that person's sign-in from that
# address for fifteen minutes, on top of the per-address limit the sign-in
# routes already have. The count is kept per person and address, so wrong
# passwords typed at one computer never keep the person out at another.
LOCKOUT_FAILURES = 10
LOCKOUT_SECONDS = 15 * 60
# how many addresses are remembered for one person (the oldest goes first);
# one with no lock and nothing wrong for fifteen minutes is forgotten
TRIES_ADDRESSES_KEPT = 20
_ADDRESS_MAX = 64

MIN_PASSWORD_LEN = 8
_USERNAME_RE = re.compile(r"[a-z0-9][a-z0-9._-]{2,49}")
# the audit log writes these two for a sign-in with no user row and for the
# app itself: nobody signs in under them
RESERVED_USERNAMES = frozenset({"operator", "system"})
# a direct sign-in code for one company's own users: letters and digits
_LINK_RE = re.compile(r"[A-Za-z0-9_-]{16,64}")

ROLE_ADMIN = "admin"


class FirmError(Exception):
    """A change the directory refuses. ``str(exc)`` is the sentence to show."""


class FirmExists(FirmError):
    """This install already has a firm profile."""


# The time, as the lockout reads it. Tests replace it; nothing sleeps.
clock = time.time

_lock = threading.RLock()
_cache: dict = {"stamp": None, "data": None}
_dummy: dict = {"hash": None}


def supported() -> bool:
    """Whether this install can hold a firm profile: SQLite company files
    (the desktop app, Server Edition). Never a PostgreSQL server, and never
    the in-memory database."""
    return DATABASE_URL.startswith("sqlite:///") and ":memory:" not in DATABASE_URL


def _data_dir() -> Path:
    from app.services import company_service

    return company_service.data_dir()


def path() -> Path:
    return _data_dir() / FILE_NAME


def audit_path() -> Path:
    return _data_dir() / AUDIT_FILE_NAME


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Reading and writing the file
# ---------------------------------------------------------------------------


def _valid(data) -> bool:
    return (
        isinstance(data, dict)
        and isinstance(data.get("firm_id"), str)
        and bool(data.get("firm_id"))
        and isinstance(data.get("people"), dict)
        and all(isinstance(p, dict) for p in data["people"].values())
    )


def _read_file() -> dict | None:
    """The directory as it is on disk, or None when there is none. A file
    that cannot be read or is not a directory is NOT "no firm profile": it
    raises, so a damaged file never turns the install back into one whose
    sign-in screen names every company.

    A file of no length at all is none: ``create`` claims the name with an
    empty file before it fills it, and an app stopped between the two
    leaves one. Nothing was made, and no save ever writes an empty file."""
    target = path()
    try:
        text = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    if text == "":
        return None
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise FirmError(DAMAGED_MESSAGE) from exc
    if not _valid(data):
        raise FirmError(DAMAGED_MESSAGE)
    data.setdefault("name", "")
    data.setdefault("links", {})
    if not isinstance(data["links"], dict):
        data["links"] = {}
    return data


DAMAGED_MESSAGE = (
    "The firm profile on this computer cannot be read. Put back the copy "
    "kept beside it, firm.json.bak in the data folder, or the newest "
    "firm-directory file from the backups folder, under the name "
    "firm.json; or ask whoever looks after this install."
)


def load(assume_supported: bool = False) -> dict | None:
    """The directory, or None when this install has no firm profile. Read
    again only when the file has changed. The answer is the cache's own
    object: callers read it and never change it (``_change`` does).

    ``assume_supported`` is for the code that makes a company FILE, which
    is a SQLite install's by definition: the desktop launcher makes one
    before any server has started, in a process that has no database URL
    of its own to ask."""
    if not assume_supported and not supported():
        return None
    target = path()
    try:
        stat = target.stat()
    except FileNotFoundError:
        with _lock:
            _cache.update(stamp=None, data=None)
        return None
    # every save is a new file moved over the old one, so the file's own
    # number changes with it: two saves of the same length inside one tick
    # of the file system's clock (another process's, say a password reset
    # and then a second) still read as a change
    stamp = (str(target), stat.st_ino, stat.st_mtime_ns, stat.st_size)
    with _lock:
        if _cache["stamp"] == stamp and _cache["data"] is not None:
            return _cache["data"]
        data = _read_file()
        _cache.update(stamp=stamp if data is not None else None, data=data)
        return data


def exists() -> bool:
    """Whether this install has a firm profile. A directory that is there
    but cannot be read still counts: the install stays a firm's, and says
    nothing to a caller who has not signed in."""
    if not supported():
        return False
    try:
        return load() is not None
    except FirmError:
        return True


def damaged() -> bool:
    """Whether this install has a firm profile that cannot be read. The
    sign-in page says so in words (DAMAGED_MESSAGE): every sign-in is
    refused until the file is put back, and "Incorrect username or
    password" alone would send the person after the wrong thing. The
    sentence names no company and no person."""
    if not supported():
        return False
    try:
        load()
    except FirmError:
        return True
    return False


def forget_cache() -> None:
    """For tests that move the data folder."""
    with _lock:
        _cache.update(stamp=None, data=None)


# Windows refuses to move a file over one another process has open, and the
# desktop app runs a server per open company, each reading this directory.
# The move is asked for again for about a second before it is given up.
WINDOWS_REPLACE_PAUSES = (0.05, 0.1, 0.15, 0.2, 0.25, 0.25)
_REPLACE_PAUSES = WINDOWS_REPLACE_PAUSES if os.name == "nt" else ()
_pause = time.sleep


def _move_into_place(tmp: Path, target: Path) -> None:
    for wait in _REPLACE_PAUSES:
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            _pause(wait)
    os.replace(tmp, target)


def _write_private(target: Path, text: str) -> None:
    """Write a file only this account can read, whole: made with mode 600
    from the start in the same folder, flushed to disk, then moved over the
    old one. A reader sees the old file or the new one, never half of one."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        _move_into_place(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    if os.name != "nt":
        os.chmod(target, 0o600)


def _dump(data: dict) -> str:
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def _save(data: dict, keep_previous: bool) -> None:
    target = path()
    if keep_previous:
        try:
            before = target.read_text(encoding="utf-8")
        except OSError:
            before = None
        if before:
            try:
                _write_private(target.with_name(PREVIOUS_FILE_NAME), before)
            except OSError:
                # the change itself still goes through
                logger.warning("could not keep the previous firm directory")
    _write_private(target, _dump(data))
    _cache.update(stamp=None, data=None)


LOCK_FILE_NAME = ".firm.lock"


@contextmanager
def _between_processes(lock_file: Path | None = None):
    """One change at a time across processes too: the desktop app runs a
    server per open company, each with this directory. An advisory lock on
    a small file beside it, held for the read, the change and the write.
    Where the lock cannot be taken (a file system without locks), the
    change goes on as it would in one process: reading again first and
    writing whole.

    ``lock_file`` is another small file to lock in place of the
    directory's, for other work of this install that one process does at a
    time (app/services/blank_company.py). What the block is given says
    whether the lock is held."""
    fd = None
    held = False
    try:
        try:
            fd = os.open(
                lock_file or path().with_name(LOCK_FILE_NAME),
                os.O_RDWR | os.O_CREAT,
                0o600,
            )
            if os.name == "nt":
                import msvcrt

                # LK_LOCK gives up after ten seconds. Several servers each
                # making changes can keep it longer than that, and going on
                # without it could write over another's change: ask again,
                # for up to a minute.
                for last in (False,) * 5 + (True,):
                    try:
                        msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
                        break
                    except OSError:
                        if last:
                            raise
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX)
            held = True
        except OSError:
            logger.warning(
                "the lock could not be taken: %s",
                lock_file.name if lock_file else "the firm directory's",
            )
        yield held
    finally:
        if fd is not None:
            try:
                if held:
                    if os.name == "nt":
                        import msvcrt

                        os.lseek(fd, 0, os.SEEK_SET)
                        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(fd)


def _change(work, keep_previous: bool = True):
    """Read the directory from disk, let ``work(data)`` change it, write it.
    One change at a time, in this process and across processes; the file is
    read again first, so a change another process made is not written
    over. Returns what ``work`` returned."""
    with _lock, _between_processes():
        data = _read_file()
        if data is None:
            raise FirmError(NO_FIRM_MESSAGE)
        out = work(data)
        _save(data, keep_previous)
        return out


NO_FIRM_MESSAGE = "This install has no firm profile."


# ---------------------------------------------------------------------------
# People
# ---------------------------------------------------------------------------


def clean_username(username) -> str:
    return (username or "").strip().lower() if isinstance(username, str) else ""


def username_problem(username: str) -> str | None:
    if not _USERNAME_RE.fullmatch(username):
        return "Username must be 3-50 characters: letters, digits, . _ -"
    if username in RESERVED_USERNAMES:
        return "That username is kept for SlowBooks Pro itself. Choose another."
    return None


def _role_problem(role) -> str | None:
    from app.models.users import VALID_ROLES

    return None if role in VALID_ROLES else "Invalid role"


def _password_problem(password) -> str | None:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LEN:
        return f"Password must be at least {MIN_PASSWORD_LEN} characters"
    return None


def password_problem(password) -> str | None:
    """Why this cannot be a firm person's password, or None."""
    return _password_problem(password)


def _new_person(display_name: str, role: str, password: str, must_change: bool) -> dict:
    from app.services.auth import hash_password

    return {
        "display_name": display_name,
        "role": role,
        "is_active": True,
        "password_hash": hash_password(password),
        "must_change_password": bool(must_change),
        "session_version": 0,
        "created_at": _now_iso(),
        "last_login_at": None,
    }


def create(name: str, username: str, display_name: str, password: str) -> dict:
    """Make this install's firm profile: its name and the first person, who
    is the firm's administrator. Refused when there is one already (the
    file is made exclusively, so of two at once only one is made). An
    empty file left by a create that never finished is not one."""
    if not supported():
        raise FirmError(NOT_SUPPORTED_MESSAGE)
    name = (name or "").strip()
    if not name:
        raise FirmError("Enter the firm's name.")
    if len(name) > 200:
        raise FirmError("The firm's name must be 200 characters or fewer.")
    username = clean_username(username)
    problem = username_problem(username) or _password_problem(password)
    if problem:
        raise FirmError(problem)
    display_name = (display_name or "").strip()[:200] or username.title()
    data = {
        "version": VERSION,
        "firm_id": secrets.token_hex(16),
        "name": name,
        "created_at": _now_iso(),
        "people": {username: _new_person(display_name, ROLE_ADMIN, password, False)},
        "links": {},
    }
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    # under the lock every change holds, for the claim and the write both:
    # an empty file seen from inside it is one nobody is filling
    with _lock, _between_processes():
        try:
            # the claim: made exclusively, empty, then filled by a whole write
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            try:
                left_empty = target.stat().st_size == 0
            except OSError:
                left_empty = False
            if not left_empty:
                raise FirmExists("This install already has a firm profile.") from None
            # left by an app that stopped before filling it: claimed over
        else:
            os.close(fd)
        try:
            _write_private(target, _dump(data))
        except BaseException:
            try:
                os.unlink(target)
            except OSError:
                pass
            raise
        _cache.update(stamp=None, data=None)
    audit(username, "firm created", username, {"firm": name, "role": ROLE_ADMIN})
    return public_person(username, data["people"][username])


NOT_SUPPORTED_MESSAGE = (
    "A firm profile needs the desktop app or the Windows Server Edition for now."
)


def firm_id() -> str | None:
    data = load()
    return data["firm_id"] if data else None


def firm_name() -> str:
    data = load()
    return (data.get("name") or "") if data else ""


def person(username: str) -> dict | None:
    """The person's own record (hash included: for this module's callers in
    the sign-in path only), or None."""
    data = load()
    if not data:
        return None
    found = data["people"].get(clean_username(username))
    return found if isinstance(found, dict) else None


# A person's record keeps the wrong passwords per address they came from:
#   "sign_in_tries": {address: {"failed": n, "locked_until": t or None,
#                               "at": when the last one was}}
TRIES_KEY = "sign_in_tries"


def clean_address(address) -> str:
    return address.strip()[:_ADDRESS_MAX] if isinstance(address, str) else ""


def _tries(record: dict) -> dict:
    """The record's tries, as stored (anything that is not one is dropped)."""
    found = record.get(TRIES_KEY)
    if not isinstance(found, dict):
        return {}
    return {a: e for a, e in found.items() if isinstance(e, dict)}


def _locked_until(entry) -> float | None:
    until = entry.get("locked_until") if isinstance(entry, dict) else None
    return until if isinstance(until, (int, float)) else None


def locked_at(record: dict, address: str, now: float | None = None) -> bool:
    """Whether this person's sign-in from this address is locked."""
    until = _locked_until(_tries(record).get(clean_address(address)))
    return until is not None and (clock() if now is None else now) < until


def _latest_lock(record: dict, now: float | None = None) -> float | None:
    now = clock() if now is None else now
    live = [
        until
        for until in map(_locked_until, _tries(record).values())
        if until is not None and now < until
    ]
    return max(live) if live else None


def locked(record: dict, now: float | None = None) -> bool:
    """Whether this person's sign-in is locked from any address."""
    return _latest_lock(record, now) is not None


def _keep_tries(record: dict, tries: dict, at: float) -> None:
    """Store the tries, small: without what has run out, and never more
    addresses than are kept."""
    live = {}
    for address, entry in tries.items():
        until = _locked_until(entry)
        seen = entry.get("at")
        seen = seen if isinstance(seen, (int, float)) else at
        if (until is not None and at < until) or (
            int(entry.get("failed") or 0) > 0 and at - seen < LOCKOUT_SECONDS
        ):
            live[address] = {
                "failed": int(entry.get("failed") or 0),
                "locked_until": until if until is not None and at < until else None,
                "at": seen,
            }
    by_age = sorted(live, key=lambda a: live[a]["at"])
    for address in by_age[: max(0, len(by_age) - TRIES_ADDRESSES_KEPT)]:
        del live[address]
    if live:
        record[TRIES_KEY] = live
    else:
        record.pop(TRIES_KEY, None)
    # what a record from before the count was kept per address carried
    record.pop("failed_attempts", None)
    record.pop("locked_until", None)


def _note_wrong(record: dict, address: str, at: float) -> bool:
    """Count one wrong try from this address; the tenth locks the person's
    sign-in from it. True when this one locked it."""
    tries = _tries(record)
    entry = tries.get(address) or {}
    failed = int(entry.get("failed") or 0) + 1
    locks = failed >= LOCKOUT_FAILURES
    tries[address] = {
        "failed": 0 if locks else failed,
        "locked_until": at + LOCKOUT_SECONDS if locks else None,
        "at": at,
    }
    _keep_tries(record, tries, at)
    return locks


def _note_right(record: dict, address: str, at: float) -> None:
    """A sign-in from this address clears what was counted against it
    there, and nothing counted against it anywhere else."""
    tries = _tries(record)
    tries.pop(address, None)
    _keep_tries(record, tries, at)


def _forget_tries(record: dict) -> None:
    record.pop(TRIES_KEY, None)
    record.pop("failed_attempts", None)
    record.pop("locked_until", None)


def public_person(username: str, record: dict) -> dict:
    """What a page is shown of a person: never the hash. ``locked`` is a
    lock from any address; ``locked_until`` is when the last of them ends."""
    until = _latest_lock(record)
    return {
        "username": username,
        "display_name": record.get("display_name") or "",
        "role": record.get("role") or "",
        "is_active": bool(record.get("is_active")),
        "must_change_password": bool(record.get("must_change_password")),
        "locked": until is not None,
        "locked_until": (
            datetime.fromtimestamp(until, timezone.utc).isoformat(timespec="seconds")
            if until is not None
            else None
        ),
        "created_at": record.get("created_at"),
        "last_login_at": record.get("last_login_at"),
        # an administrator's recovery codes: how many are unused, and when
        # one was last used. Never the codes, which are not kept.
        "recovery_codes_left": recovery_left(record),
        "recovered_at": (
            (_recovery(record) or {}).get("used_at")
            if recovery_left(record) is not None
            else None
        ),
    }


def people() -> list[dict]:
    data = load()
    if not data:
        return []
    return [public_person(u, r) for u, r in sorted(data["people"].items())]


def active_people() -> list[tuple[str, dict]]:
    """(username, record) of everyone whose sign-in is on, by username."""
    data = load()
    if not data:
        return []
    return [(u, r) for u, r in sorted(data["people"].items()) if r.get("is_active")]


def _active_admins(data: dict, besides: str | None = None) -> int:
    return sum(
        1
        for u, r in data["people"].items()
        if u != besides and r.get("is_active") and r.get("role") == ROLE_ADMIN
    )


def is_admin(username: str) -> bool:
    record = person(username)
    return bool(record and record.get("is_active") and record.get("role") == ROLE_ADMIN)


LAST_ADMIN_MESSAGE = "The firm must keep one active administrator."


def add_person(actor: str, username: str, display_name: str, role: str) -> dict:
    """Add a person to the firm with a one-time password, returned once as
    ``password``: they replace it at their first sign-in."""
    from app.services.auth import one_time_password

    username = clean_username(username)
    problem = username_problem(username) or _role_problem(role)
    if problem:
        raise FirmError(problem)
    display_name = (display_name or "").strip()[:200] or username.title()
    one_time = one_time_password()

    def work(data):
        if username in data["people"]:
            raise FirmError("Username already exists")
        data["people"][username] = _new_person(display_name, role, one_time, True)
        return public_person(username, data["people"][username])

    out = _change(work)
    audit(actor, "person added", username, {"role": role})
    out["password"] = one_time  # shown once; never stored or logged
    return out


def update_person(
    actor: str,
    username: str,
    *,
    display_name: str | None = None,
    role: str | None = None,
    is_active: bool | None = None,
) -> dict:
    """Change a person's name, role or whether their sign-in is on. A role
    change and turning a sign-in off end that person's open sessions in
    every company at their next request."""
    username = clean_username(username)
    if role is not None and _role_problem(role):
        raise FirmError("Invalid role")
    changed: dict = {}

    def work(data):
        record = data["people"].get(username)
        if record is None:
            raise FirmError(NO_PERSON_MESSAGE)
        was_admin = record.get("is_active") and record.get("role") == ROLE_ADMIN
        stays_admin = (
            record.get("is_active") if is_active is None else is_active
        ) and ((record.get("role") if role is None else role) == ROLE_ADMIN)
        if was_admin and not stays_admin and not _active_admins(data, username):
            raise FirmError(LAST_ADMIN_MESSAGE)
        ends = False
        if display_name is not None:
            new = display_name.strip()[:200] or username.title()
            if new != record.get("display_name"):
                changed["display_name"] = new
                record["display_name"] = new
        if role is not None and role != record.get("role"):
            changed["role"] = role
            record["role"] = role
            ends = True
        if is_active is not None and bool(is_active) != bool(record.get("is_active")):
            changed["is_active"] = bool(is_active)
            record["is_active"] = bool(is_active)
            ends = True
            if is_active:
                # turned back on: the old locks and counts do not carry over
                _forget_tries(record)
        if ends:
            record["session_version"] = int(record.get("session_version") or 0) + 1
            # the codes were that administrator's, as they were: a sign-in
            # turned off or on, or a role changed, leaves none. An
            # administrator is shown a new set at their next sign-in.
            _void_recovery(record)
        return public_person(username, record)

    out = _change(work)
    if changed:
        audit(actor, "person changed", username, changed)
    return out


NO_PERSON_MESSAGE = "That person is not in the firm profile."


def reset_password(actor: str, username: str) -> dict:
    """A one-time password for a person, returned once as ``password``.
    Their open sessions end, and a lock on their sign-in is lifted."""
    from app.services.auth import hash_password, one_time_password

    username = clean_username(username)
    one_time = one_time_password()
    hashed = hash_password(one_time)

    def work(data):
        record = data["people"].get(username)
        if record is None:
            raise FirmError(NO_PERSON_MESSAGE)
        record["password_hash"] = hashed
        record["must_change_password"] = True
        # someone else set this password: the person's codes go with the
        # old one, and a new set is shown when they choose their own
        _void_recovery(record)
        _forget_tries(record)
        record["session_version"] = int(record.get("session_version") or 0) + 1
        return public_person(username, record)

    out = _change(work)
    audit(actor, "password reset", username, {})
    out["password"] = one_time  # shown once; never stored or logged
    return out


def set_own_password(username: str, new_password: str) -> int:
    """The person's own new password. Their other sessions end; the answer
    is the session version the session that made the change keeps."""
    from app.services.auth import hash_password

    username = clean_username(username)
    problem = _password_problem(new_password)
    if problem:
        raise FirmError(problem)
    hashed = hash_password(new_password)

    def work(data):
        record = data["people"].get(username)
        if record is None or not record.get("is_active"):
            raise FirmError(NO_PERSON_MESSAGE)
        record["password_hash"] = hashed
        record["must_change_password"] = False
        record["session_version"] = int(record.get("session_version") or 0) + 1
        return record["session_version"]

    version = _change(work)
    audit(username, "password changed", username, {})
    return version


def end_sessions(username: str) -> None:
    """End every session this person has, in every company, at its next
    request (they signed out). Nothing else about them changes, and the
    firm's log has no line for it: nothing in the firm profile changed."""
    username = clean_username(username)

    def work(data):
        record = data["people"].get(username)
        if record is None:
            raise FirmError(NO_PERSON_MESSAGE)
        record["session_version"] = int(record.get("session_version") or 0) + 1

    _change(work, keep_previous=False)


def admin_usernames() -> list[str]:
    """The firm's active administrators, by username."""
    return [u for u, r in active_people() if r.get("role") == ROLE_ADMIN]


def reset_at_the_computer(username: str, new_password: str, how: str) -> int:
    """A firm administrator's new password, set at the computer that holds
    the books when theirs is forgotten (the caller has proven that). Only
    an active administrator's; their sessions end, a lock from wrong
    passwords is lifted, and the firm's log says how it was done."""
    from app.services.auth import hash_password

    username = clean_username(username)
    problem = _password_problem(new_password)
    if problem:
        raise FirmError(problem)
    hashed = hash_password(new_password)

    def work(data):
        record = data["people"].get(username)
        if (
            record is None
            or not record.get("is_active")
            or record.get("role") != ROLE_ADMIN
        ):
            raise FirmError(NO_PERSON_MESSAGE)
        record["password_hash"] = hashed
        record["must_change_password"] = False
        _forget_tries(record)
        record["session_version"] = int(record.get("session_version") or 0) + 1
        return record["session_version"]

    version = _change(work)
    audit("at the computer", "administrator password reset", username, {"how": how})
    return version


# ---------------------------------------------------------------------------
# Recovery codes: a firm administrator's own way back in
# ---------------------------------------------------------------------------
#
# Ten codes, made and shown once to the administrator themselves. Each sets
# a new password one time. The directory keeps only a keyed hash of each
# (HMAC-SHA256 under a random key this firm profile keeps for nothing
# else, over the username and the code): a code is 16 characters drawn
# from 31 with the `secrets` module, about 79 bits, so a fast hash is
# enough and nothing in the file lets a code be read back.

RECOVERY_CODES = 10
# no 0 or O, no 1, I or L
RECOVERY_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
RECOVERY_GROUPS = 4
RECOVERY_GROUP_LENGTH = 4
RECOVERY_LOW = 3
RECOVERY_KEY = "recovery"
RECOVERY_SALT_KEY = "recovery_salt"
_RECOVERY_LENGTH = RECOVERY_GROUPS * RECOVERY_GROUP_LENGTH


def _new_recovery_code() -> str:
    text = "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(_RECOVERY_LENGTH))
    return "-".join(
        text[at : at + RECOVERY_GROUP_LENGTH]
        for at in range(0, _RECOVERY_LENGTH, RECOVERY_GROUP_LENGTH)
    )


def clean_recovery_code(typed) -> str:
    """A typed code as it was made, without its hyphens: either case, with
    or without hyphens or spaces. "" for anything that cannot be a code."""
    if not isinstance(typed, str):
        return ""
    text = "".join(ch for ch in typed.upper() if ch not in "- \t")
    if len(text) != _RECOVERY_LENGTH or any(ch not in RECOVERY_ALPHABET for ch in text):
        return ""
    return text


def _recovery_salt(data: dict) -> bytes:
    salt = data.get(RECOVERY_SALT_KEY)
    if not isinstance(salt, str) or len(salt) != 64:
        salt = secrets.token_hex(32)
        data[RECOVERY_SALT_KEY] = salt
    return bytes.fromhex(salt)


def _recovery_hash(salt: bytes, username: str, code: str) -> str:
    return hmac.new(
        salt, f"{username}\0{code}".encode("utf-8"), hashlib.sha256
    ).hexdigest()


def _recovery(record) -> dict | None:
    kept = record.get(RECOVERY_KEY) if isinstance(record, dict) else None
    if not isinstance(kept, dict) or not isinstance(kept.get("hashes"), list):
        return None
    return kept


def _is_active_admin(record) -> bool:
    return (
        isinstance(record, dict)
        and bool(record.get("is_active"))
        and record.get("role") == ROLE_ADMIN
    )


def recovery_left(record) -> int | None:
    """How many of this administrator's codes are unused; None for a
    person who has no set (nobody but an administrator has one)."""
    kept = _recovery(record)
    if kept is None or not _is_active_admin(record):
        return None
    return len(kept["hashes"])


def recovery_owed(record) -> bool:
    """Whether this person is to be shown a set of codes before they go
    on: an administrator with a password of their own who has no set, or
    was shown one and has not yet said they saved it."""
    if not _is_active_admin(record) or record.get("must_change_password"):
        return False
    kept = _recovery(record)
    return kept is None or not kept.get("saved")


def _void_recovery(record: dict) -> None:
    record.pop(RECOVERY_KEY, None)


def make_recovery_codes(username: str, saved: bool = False) -> list[str]:
    """A new set of codes for this administrator, returned this once; any
    set they had stops working. ``saved`` is False for a set the person
    still has to say they saved (they are shown a new one until they do)."""
    username = clean_username(username)
    codes = [_new_recovery_code() for _ in range(RECOVERY_CODES)]

    def work(data):
        record = data["people"].get(username)
        if not _is_active_admin(record) or record.get("must_change_password"):
            raise FirmError(NO_PERSON_MESSAGE)
        salt = _recovery_salt(data)
        record[RECOVERY_KEY] = {
            "hashes": [
                _recovery_hash(salt, username, clean_recovery_code(code))
                for code in codes
            ],
            "made_at": _now_iso(),
            "saved": bool(saved),
            "used_at": None,
        }

    _change(work)
    audit(username, "recovery codes made", username, {"made": RECOVERY_CODES})
    return codes


def recovery_codes_saved(username: str) -> None:
    """The administrator says they have saved the set they were shown."""
    username = clean_username(username)

    def work(data):
        record = data["people"].get(username)
        kept = _recovery(record)
        if kept is None or not _is_active_admin(record):
            raise FirmError(NO_PERSON_MESSAGE)
        kept["saved"] = True

    _change(work, keep_previous=False)


def recover(
    username: str,
    code: str,
    new_password: str,
    now: float | None = None,
    address: str = "",
) -> bool:
    """Set a firm administrator's new password with one of their recovery
    codes. True when it was done: the code is used up, their sessions end,
    and locks from wrong passwords are lifted.

    The new password is hashed, the typed code is compared with ten kept
    hashes and the directory is written once whatever the outcome, so a
    wrong code, a username that is not there, a person who is not an
    administrator, a sign-in turned off and a locked one cannot be told
    apart by the answer or by how long it took. A try that fails counts
    against the person at the address it came from, with their wrong
    passwords: the tenth locks their sign-in from there for fifteen
    minutes, and while it is locked a right code is refused too."""
    from app.services.auth import hash_password

    if _password_problem(new_password):
        raise FirmError(_password_problem(new_password))
    hashed = hash_password(new_password)
    username = clean_username(username)
    address = clean_address(address)
    typed = clean_recovery_code(code)
    at = clock() if now is None else now
    outcome: dict = {}

    def work(data):
        record = data["people"].get(username)
        salt = _recovery_salt(data)
        given = _recovery_hash(salt, username, typed or "-")
        kept = _recovery(record) if _is_active_admin(record) else None
        hashes = [h for h in (kept or {}).get("hashes", []) if isinstance(h, str)]
        # always ten comparisons, each of the whole hash
        slots = (hashes + [_NO_CODE] * RECOVERY_CODES)[:RECOVERY_CODES]
        found = None
        for slot in slots:
            if hmac.compare_digest(slot, given):
                found = slot
        counted = (
            isinstance(record, dict)
            and bool(record.get("is_active"))
            and not locked_at(record, address, at)
        )
        if found is not None and typed and counted and kept is not None:
            kept["hashes"] = [h for h in kept["hashes"] if h != found]
            kept["used_at"] = _now_iso()
            record["password_hash"] = hashed
            record["must_change_password"] = False
            _forget_tries(record)
            record["session_version"] = int(record.get("session_version") or 0) + 1
            outcome["left"] = len(kept["hashes"])
            return
        if counted and _note_wrong(record, address, at):
            outcome["locked"] = True

    try:
        _change(work)
    except (FirmError, OSError):
        # no directory, one that cannot be read, or one that could not be
        # written just now: the ordinary refusal
        logger.warning("the firm directory could not be written at a recovery")
        return False
    if outcome.get("locked"):
        audit(
            "system",
            "sign-in locked",
            username,
            {"minutes": LOCKOUT_SECONDS // 60, "address": address},
        )
    if "left" not in outcome:
        return False
    audit(
        username,
        "recovered with a recovery code",
        username,
        {"left": outcome["left"], "address": address},
    )
    return True


# a slot no typed code hashes to
_NO_CODE = "0" * 64


# ---------------------------------------------------------------------------
# The sign-in check
# ---------------------------------------------------------------------------


def dummy_hash() -> str:
    """A hash nobody's password matches, made once with the app's own
    hasher, so a sign-in for a username that is not there, is turned off or
    is locked costs the same one argon2 check as a wrong password."""
    with _lock:
        if _dummy["hash"] is None:
            from app.services.auth import hash_password

            _dummy["hash"] = hash_password(secrets.token_urlsafe(32))
        return _dummy["hash"]


def check_sign_in(
    username: str, password: str, now: float | None = None, address: str = ""
):
    """(username, record) when the password is this active person's and
    their sign-in from ``address`` is not locked; else None. One argon2
    check whatever the outcome, and one write of the directory whatever the
    outcome, so an unknown username, a sign-in turned off, a locked one and
    a wrong password cannot be told apart by the answer or by how long it
    took.

    A wrong password is counted against the person at the address it came
    from (the one the rate limit goes by); the tenth locks their sign-in
    from that address for fifteen minutes. While it is locked nothing from
    there is counted and nothing from there signs in, the right password
    included; the person signs in from any other address as ever. A sign-in
    clears the count of its own address."""
    from app.services.auth import verify_password

    # made before anything is looked up: the first call after a start pays
    # for it whoever is asked for
    dummy = dummy_hash()
    username = clean_username(username)
    address = clean_address(address)
    at = clock() if now is None else now
    outcome: dict = {}

    def work(data):
        record = data["people"].get(username)
        usable = (
            isinstance(record, dict)
            and bool(record.get("is_active"))
            and not locked_at(record, address, at)
        )
        stored = record.get("password_hash") if usable else None
        matched = verify_password(password, stored or dummy) and usable
        outcome["checked"] = True
        if not usable:
            return
        if matched:
            _note_right(record, address, at)
            record["last_login_at"] = _now_iso()
            outcome["record"] = dict(record)
            return
        if _note_wrong(record, address, at):
            outcome["locked"] = True

    try:
        _change(work, keep_previous=False)
    except FirmError:
        # no directory, or one that cannot be read: the same check, and the
        # same refusal
        verify_password(password, dummy)
        return None
    except OSError:
        # The directory could not be read or written just now (on Windows,
        # another process has it open and the move stayed refused). Never an
        # error to the person signing in: a right password signs in with
        # its count unwritten, anything else is the ordinary refusal.
        logger.warning("the firm directory could not be written at a sign-in")
        if not outcome.get("checked"):
            verify_password(password, dummy)
        outcome.pop("locked", None)
    if outcome.get("locked"):
        audit(
            "system",
            "sign-in locked",
            username,
            {"minutes": LOCKOUT_SECONDS // 60, "address": address},
        )
    if "record" not in outcome:
        return None
    return username, outcome["record"]


def session_current(username: str, version) -> bool:
    """Whether a session made for this person at this session version is
    still good: they are in the directory, their sign-in is on, and nothing
    that ends sessions (turned off, role changed, password set) has
    happened since."""
    try:
        record = person(username)
    except FirmError:
        return False
    if record is None or not record.get("is_active"):
        return False
    return int(record.get("session_version") or 0) == version


# ---------------------------------------------------------------------------
# Direct sign-in codes: one company's own (local) users
# ---------------------------------------------------------------------------


def link_for(filename: str) -> str | None:
    data = load()
    if not data:
        return None
    for code, target in data.get("links", {}).items():
        if target == filename:
            return code
    return None


def company_for_link(code) -> str | None:
    """The company file a direct sign-in code names, or None."""
    if not isinstance(code, str) or not _LINK_RE.fullmatch(code):
        return None
    try:
        data = load()
    except FirmError:
        return None
    if not data:
        return None
    found = None
    for known, target in data.get("links", {}).items():
        # every code is compared, each in constant time
        if secrets.compare_digest(known.encode(), code.encode()):
            found = target
    return found if isinstance(found, str) else None


def make_link(actor: str, filename: str) -> str:
    """A new direct sign-in code for a company, replacing any it had."""
    code = secrets.token_urlsafe(18)

    def work(data):
        links = {c: f for c, f in data.get("links", {}).items() if f != filename}
        links[code] = filename
        data["links"] = links

    _change(work)
    audit(actor, "direct sign-in link made", filename, {})
    return code


def make_missing_links(actor: str, filenames) -> int:
    """A direct sign-in code for every company named that has none yet, in
    one change (an install turned into a firm: each company's own users
    keep a way in). Returns how many were made."""
    wanted = [f for f in filenames if isinstance(f, str) and f]

    def work(data):
        links = dict(data.get("links", {}))
        have = set(links.values())
        made = 0
        for filename in wanted:
            if filename not in have:
                links[secrets.token_urlsafe(18)] = filename
                have.add(filename)
                made += 1
        data["links"] = links
        return made

    made = _change(work)
    if made:
        audit(actor, "direct sign-in links made", "", {"companies": made})
    return made


def links() -> dict:
    """{company file: its direct sign-in code}."""
    data = load()
    return {f: c for c, f in (data or {}).get("links", {}).items()}


def remove_link(actor: str, filename: str) -> bool:
    def work(data):
        links = data.get("links", {})
        kept = {c: f for c, f in links.items() if f != filename}
        data["links"] = kept
        return len(kept) != len(links)

    removed = _change(work)
    if removed:
        audit(actor, "direct sign-in link removed", filename, {})
    return removed


# ---------------------------------------------------------------------------
# Proving to be a company's administrator (bringing a company into the
# firm): a firm administrator types a company's own administrator's username
# and password. Ten attempts in a row with a password check that failed lock
# that firm administrator's proving for fifteen minutes, as ten wrong
# passwords lock a sign-in.
# ---------------------------------------------------------------------------


def proving_locked(username: str, now: float | None = None) -> bool:
    record = person(username) or {}
    until = record.get("proofs_locked_until")
    now = clock() if now is None else now
    return isinstance(until, (int, float)) and until > now


def note_proof(username: str, proved: bool) -> None:
    """Count an attempt to prove: ``proved`` (every password it checked
    was an administrator's) clears the count; the tenth in a row that was
    not locks."""
    username = clean_username(username)
    locked_now = False

    def work(data):
        nonlocal locked_now
        record = data["people"].get(username)
        if record is None:
            return
        if proved:
            record["proofs_failed"] = 0
            record["proofs_locked_until"] = None
            return
        failed = int(record.get("proofs_failed") or 0) + 1
        if failed >= LOCKOUT_FAILURES:
            record["proofs_failed"] = 0
            record["proofs_locked_until"] = clock() + LOCKOUT_SECONDS
            locked_now = True
        else:
            record["proofs_failed"] = failed

    _change(work, keep_previous=False)
    if locked_now:
        audit("system", "proving locked", username, {"minutes": LOCKOUT_SECONDS // 60})


# ---------------------------------------------------------------------------
# Removing the firm profile: the directory is kept aside, never deleted
# ---------------------------------------------------------------------------

REMOVED_PREFIX = "firm-removed-"


def set_aside(actor: str) -> Path | None:
    """Take the firm profile away: the directory file is moved aside under
    a dated name beside where it was (as private as it was), and the
    install has no firm profile from that moment. Returns where it went."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    with _lock, _between_processes():
        target = path()
        if not target.exists():
            return None
        aside = target.with_name(f"{REMOVED_PREFIX}{stamp}.json")
        n = 2
        while aside.exists():
            aside = target.with_name(f"{REMOVED_PREFIX}{stamp}-{n}.json")
            n += 1
        os.replace(target, aside)
        previous = target.with_name(PREVIOUS_FILE_NAME)
        if previous.exists():
            try:
                os.replace(previous, aside.with_name(aside.name + ".bak"))
            except OSError:
                logger.warning("could not move the previous firm directory aside")
        _cache.update(stamp=None, data=None)
    audit(actor, "firm profile removed", "", {"kept_as": aside.name})
    return aside


# ---------------------------------------------------------------------------
# The firm's own log
#
# A change to the firm profile is nobody's company's: it is written here,
# one JSON line each, beside the directory and as private as it is. A
# change to a person's row inside a company (their role there, taken out of
# it) is in that company's own audit log, as every users change is.
# Never a password, a hash or a session value.
# ---------------------------------------------------------------------------

_AUDIT_NEVER = ("password", "hash", "session", "secret", "token", "code")


def audit(actor: str, action: str, subject: str, details: dict | None = None) -> None:
    """Append one line. Never fatal: the change it records has been made."""
    clean = {
        k: v
        for k, v in (details or {}).items()
        if not any(word in str(k).lower() for word in _AUDIT_NEVER)
    }
    line = json.dumps(
        {
            "at": _now_iso(),
            "actor": actor or "system",
            "action": action,
            "subject": subject,
            "details": clean,
        },
        sort_keys=True,
    )
    target = audit_path()
    try:
        with _lock:
            target.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(line + "\n")
            if os.name != "nt":
                os.chmod(target, 0o600)
    except OSError:
        logger.warning("could not write the firm's log")


def audit_lines(limit: int = 200) -> list[dict]:
    """The newest lines of the firm's log, newest first."""
    try:
        rows = audit_path().read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for row in reversed(rows[-limit:] if limit else rows):
        try:
            entry = json.loads(row)
        except ValueError:
            continue
        if isinstance(entry, dict):
            out.append(entry)
    return out


# ---------------------------------------------------------------------------
# A copy beside the backups
# ---------------------------------------------------------------------------


# What each sign-in changes in a person's record. A copy beside the backups
# that differs from the directory only in these is as good as a new one.
_SIGN_IN_COUNTERS = (
    TRIES_KEY,
    "failed_attempts",
    "locked_until",
    "last_login_at",
    "proofs_failed",
    "proofs_locked_until",
)


def _what_a_copy_is_for(text: str):
    try:
        data = json.loads(text)
        for record in data["people"].values():
            for key in _SIGN_IN_COUNTERS:
                record.pop(key, None)
        return data
    except (ValueError, KeyError, TypeError, AttributeError):
        return text


def copy_to_backups(folder: Path | None = None) -> Path | None:
    """Put a dated copy of the directory in the backups folder, as private
    as the backups are, when it differs from the newest copy there; the
    newest ten are kept. Called when a company backup is made, so whatever
    carries the backups off this computer carries the firm profile too.
    Never fatal. Returns the copy made, or None."""
    if not supported():
        return None
    try:
        text = path().read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        if folder is None:
            from app.services import storage

            folder = storage.backups_root()
        folder.mkdir(parents=True, exist_ok=True)
        copies = sorted(folder.glob(BACKUP_PREFIX + "*.json"))
        if copies:
            try:
                newest = copies[-1].read_text(encoding="utf-8")
                if _what_a_copy_is_for(newest) == _what_a_copy_is_for(text):
                    return None
            except OSError:
                pass
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        made = folder / f"{BACKUP_PREFIX}{stamp}.json"
        _write_private(made, text)
        for old in sorted(folder.glob(BACKUP_PREFIX + "*.json"))[:-BACKUP_KEEP]:
            old.unlink(missing_ok=True)
        return made
    except OSError:
        logger.warning("could not copy the firm directory beside the backups")
        return None
