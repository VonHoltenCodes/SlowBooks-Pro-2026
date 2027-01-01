# ============================================================================
# Automatic updates, off by default (#1991): the rules, the kept state and
# the staged installer
#
# "Install updates automatically" is an administrator's choice, off until
# one turns it on. A Server Edition host then updates itself overnight and
# the desktop app installs a new version when it is closed. This module is
# the part every edition shares and that runs anywhere:
#
#   - where things are kept: one folder per install (``Places``), holding
#     the choice itself (auto-update.json), what has happened
#     (update-state.json) and the staged installer (updates/)
#   - the rules, as functions of the kept state and a clock handed in:
#       * stable releases and their patches only, never a release candidate,
#         also on a computer that is running one
#       * a version is installed no sooner than WAIT after THIS install
#         first saw it
#       * a version whose install failed is never tried again by itself
#       * a download that fails is tried on DOWNLOAD_NIGHTS nights, then an
#         administrator is told and it stops
#   - staging: the installer is downloaded and verified by exactly the
#     checks Update now runs (app_update.download and app_update.verify),
#     kept under a fixed name in the staging folder, and verified again,
#     every check, immediately before it is used
#
# Nothing here chooses an address, a checksum or a signer: those stay in
# app_update, which reads the published manifest itself. Nothing here runs
# an installer either; that is auto_update_server and auto_update_desktop.
# ============================================================================

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import stat
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from app import __version__
from app.services import app_update

SCHEMA = 1

# The decided numbers (#1991).
WAIT = timedelta(days=3)
DOWNLOAD_NIGHTS = 3
QUIET_SECONDS = 15 * 60
WINDOW_HOURS = 4
DEFAULT_HOUR = 2
# Not decided by the owner: after this many nights in a row on which the
# server was never quiet inside its window, an administrator is told.
BUSY_NIGHTS_NOTICE = 7
# An install that was handed over and never reported back is taken as lost
# after this long.
PENDING_LOST_AFTER = timedelta(hours=6)

SETTINGS_FILE = "auto-update.json"
STATE_FILE = "update-state.json"
STAGE_FOLDER = "updates"
HOME_FOLDER = "SlowBooksPro"

_ATTEMPTS_KEPT = 30
_CLOCK_SLACK = timedelta(minutes=5)
_BASE = re.compile(r"^(\d{1,4}\.\d{1,4}\.\d{1,4})(.*)$")
_NIGHT = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# How each install that is not offered the choice is updated, in one
# sentence (Settings shows it in place of the choice).
HOW_LINUX = (
    "On Linux, SlowBooks Pro is updated the way it was installed, by pulling "
    "the new source or the new Docker image; it does not update itself."
)
HOW_DOCKER = (
    "A Docker install is updated by pulling the new image and starting the "
    "container again; it does not update itself."
)
HOW_SOURCE = (
    "A copy run from the source is updated with git; it does not update itself."
)


# ---------------------------------------------------------------------------
# Where things are kept
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Places:
    """One install's folder: the choice, the state and the staged file."""

    home: Path

    @property
    def settings(self) -> Path:
        return self.home / SETTINGS_FILE

    @property
    def state(self) -> Path:
        return self.home / STATE_FILE

    @property
    def stage(self) -> Path:
        return self.home / STAGE_FOLDER


def home_for(
    kind: str,
    platform: str | None = None,
    *,
    environ=None,
    user_home: Path | None = None,
    program_data: Path | None = None,
) -> Path | None:
    """The folder an install keeps its update files in, or None where
    automatic updates are not offered.

    A Windows server: ``C:\\ProgramData\\SlowBooksPro`` (``program_data``
    is the machine's ProgramData folder, asked of Windows by the caller).
    The desktop app: the person's own ``%LOCALAPPDATA%\\SlowBooksPro`` on
    Windows and ``~/Library/Application Support/SlowBooksPro`` on macOS.
    The data folder's own override (--data-dir) does not move it: the
    choice is the computer's, not one data folder's."""
    platform = sys.platform if platform is None else platform
    environ = os.environ if environ is None else environ
    user_home = Path.home() if user_home is None else user_home
    if kind == "server":
        if platform != "win32" or program_data is None:
            return None
        return Path(program_data) / HOME_FOLDER
    if kind != "desktop":
        return None
    if platform == "win32":
        base = environ.get("LOCALAPPDATA") or str(user_home / "AppData" / "Local")
        return Path(base) / HOME_FOLDER
    if platform == "darwin":
        return user_home / "Library" / "Application Support" / HOME_FOLDER
    return None


# ---------------------------------------------------------------------------
# Small files, written whole
# ---------------------------------------------------------------------------


def _read_json(path: Path) -> dict | None:
    """The object in ``path``, or None when there is none or it cannot be
    read as one. utf-8-sig: the server's apply script writes the state file
    from Windows PowerShell."""
    try:
        if path.is_symlink() or not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_json(path: Path, data: dict) -> None:
    """Written beside the file and moved into place, so a reader never sees
    half of it and a power cut leaves the old one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        with open(tmp, "x", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.flush()
            os.fsync(fh.fileno())
        _replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


_TRIES = 5
_TRY_WAIT_SECONDS = 0.1


def _replace(src: Path, dst: Path) -> None:
    """os.replace, tried again for a moment when Windows refuses it because
    another program has the file open just now (the page reading the
    record, a scanner)."""
    for attempt in range(_TRIES):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == _TRIES - 1:
                raise
            time.sleep(_TRY_WAIT_SECONDS)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def _when(text) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


# ---------------------------------------------------------------------------
# The choice: off by default
# ---------------------------------------------------------------------------


class SettingRefused(ValueError):
    pass


def parse_hour(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 23:
        raise SettingRefused("Choose an hour from 0 (midnight) to 23 (11 PM).")
    return value


def load_settings(path: Path) -> dict:
    """{"enabled", "hour"}: off, at DEFAULT_HOUR, unless the file says
    otherwise in exactly the words save_settings writes. Anything else in
    the file (another type, an hour that is not one) reads as the default."""
    raw = _read_json(path) or {}
    hour = raw.get("hour")
    if isinstance(hour, bool) or not isinstance(hour, int) or not 0 <= hour <= 23:
        hour = DEFAULT_HOUR
    return {"enabled": raw.get("enabled") is True, "hour": hour}


def save_settings(path: Path, enabled: bool, hour, who: str, now: datetime) -> dict:
    if not isinstance(enabled, bool):
        raise SettingRefused("Choose Yes or No.")
    hour = parse_hour(hour)
    _write_json(
        path,
        {
            "schema": SCHEMA,
            "enabled": enabled,
            "hour": hour,
            "changed_by": str(who or "")[:120],
            "changed_at": _iso(now),
        },
    )
    return {"enabled": enabled, "hour": hour}


# ---------------------------------------------------------------------------
# The kept state
# ---------------------------------------------------------------------------


def new_state() -> dict:
    return {
        "schema": SCHEMA,
        "first_seen": {},
        "failed_versions": {},
        "download": {},
        "staged": {},
        "night": "",
        "busy_nights": 0,
        # a night the server has not been quiet in so far, written when it
        # is first noted: counted when its window is over, restart or not
        "busy_night": "",
        # the desktop app's copies before an update, made once: the
        # version, the day, the company files, whether every one was made
        "backed_up": {},
        "pending": {},
        # the desktop app: the version and day a person said "not now" (or
        # was handed the disk image), and the disk image they were handed
        "declined": "",
        "offered": {},
        "last_result": {},
        "notice": {},
        "attempts": [],
    }


class StateBusy(Exception):
    """The state file is there and could not be opened just now. Nothing
    was changed: the caller skips this turn."""


UNREADABLE_MARK = ".unreadable-"
_SET_ASIDE_KEPT = 10
RECORD_UNREADABLE = (
    "SlowBooks Pro could not read its record of automatic updates, set the "
    "file aside and started a new record. What the old one held is not "
    "carried over: a version whose install failed before may be tried once "
    "more, and the wait for a new version starts again."
)


def _state_text(path: Path) -> str:
    """utf-8-sig: the server's apply script writes the file from Windows
    PowerShell."""
    return path.read_text(encoding="utf-8-sig")


def _set_aside(path: Path, now: datetime) -> None:
    """Move a file that is not the record out of the way, under a name with
    the time in it (an earlier one is never written over); the oldest
    beyond _SET_ASIDE_KEPT are removed. Raises OSError when it cannot."""
    stamp = now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = path.with_name(f"{path.name}{UNREADABLE_MARK}{stamp}")
    n = 2
    while os.path.lexists(target):
        target = path.with_name(f"{path.name}{UNREADABLE_MARK}{stamp}-{n}")
        n += 1
    _replace(path, target)
    try:
        older = sorted(
            (
                p
                for p in path.parent.iterdir()
                if p.name.startswith(path.name + UNREADABLE_MARK)
            ),
            key=lambda p: p.stat().st_mtime,
        )
        for extra in older[: max(0, len(older) - _SET_ASIDE_KEPT)]:
            extra.unlink()
    except OSError:
        pass


def load_state(path: Path, *, repair: bool = True, now: datetime | None = None) -> dict:
    """The state file, with every part this module reads present and of
    its type.

    - No file: a new record.
    - A file that cannot be opened just now (another program has it):
      StateBusy, after a few tries. Nothing is renamed; the caller skips
      its turn.
    - A file whose text is not the record (not JSON, or not an object): it
      is set aside under a name with the time in it, and the new record
      carries a notice saying so, and is saved at once so the next reader
      is told too. With ``repair`` False (a request that only reads) the
      file is left exactly as it is and the answer alone carries the
      notice."""
    state = new_state()
    try:
        if path.is_symlink() or not os.path.lexists(path):
            return state
    except OSError:
        raise StateBusy() from None
    raw = None
    for attempt in range(_TRIES):
        try:
            text = _state_text(path)
        except FileNotFoundError:
            return state
        except UnicodeDecodeError:
            break  # not the record
        except OSError:
            if attempt == _TRIES - 1:
                raise StateBusy() from None
            time.sleep(_TRY_WAIT_SECONDS)
            continue
        try:
            raw = json.loads(text)
        except ValueError:
            raw = None
        break
    if not isinstance(raw, dict):
        now = now or datetime.now(timezone.utc)
        set_notice(state, "record", "", RECORD_UNREADABLE, now)
        if repair:
            try:
                _set_aside(path, now)
                save_state(path, state)
            except OSError:
                raise StateBusy() from None
        return state
    for key, default in state.items():
        value = raw.get(key)
        if type(value) is type(default) and key != "schema":
            state[key] = value
    # what the apply script leaves for the next start (auto_update_server)
    if isinstance(raw.get("apply_result"), dict):
        state["apply_result"] = raw["apply_result"]
    return state


def save_state(path: Path, state: dict) -> None:
    _write_json(path, state)


def changes_recorded(before: dict, after: dict, current: dict) -> dict | None:
    """What a piece of work changed (``before`` to ``after``, both its own
    copies), put onto the record as it is on disk now (``current``). The
    record's lock is not held while an installer is downloaded, checked or
    the companies are backed up, so someone else may have written in
    between: what they changed is kept. None when they changed a part the
    work changed too: the work is given up and nothing is written. The
    one exception is the notice, where the work's newer one wins over an
    older one dismissed meanwhile."""
    changed = [
        key for key in set(before) | set(after) if before.get(key) != after.get(key)
    ]
    for key in changed:
        if key != "notice" and current.get(key) != before.get(key):
            return None
    merged = dict(current)
    for key in changed:
        if key in after:
            merged[key] = after[key]
        else:
            merged.pop(key, None)
    return merged


def record_attempt(
    state: dict, now: datetime, version: str, step: str, result: str, detail: str = ""
) -> dict:
    """One line of what was tried and how it ended; the newest
    _ATTEMPTS_KEPT are kept. The same line goes to the audit log."""
    entry = {
        "at": _iso(now),
        "version": str(version or ""),
        "step": step,
        "result": result,
        "detail": str(detail or "")[:500],
    }
    state["attempts"] = (list(state.get("attempts") or []) + [entry])[-_ATTEMPTS_KEPT:]
    return entry


def set_notice(state: dict, kind: str, version: str, text: str, now: datetime) -> None:
    """What the next administrator to sign in is told, until one of them
    dismisses it. ``kind``: "installed", "failed", "download", "busy",
    "record" (the kept record was unreadable and was started again).
    There is one notice at a time. That an install failed is the one an
    administrator most needs to read, so while it has not been dismissed
    a "busy" or "download" notice does not take its place."""
    shown = state.get("notice") or {}
    if (
        shown.get("text")
        and shown.get("kind") == "failed"
        and kind in ("busy", "download")
    ):
        return
    state["notice"] = {
        "kind": kind,
        "version": str(version or ""),
        "text": str(text or "")[:1000],
        "at": _iso(now),
    }


def notice(state: dict) -> dict | None:
    found = state.get("notice") or {}
    return dict(found) if found.get("text") else None


def dismiss_notice(state: dict) -> None:
    state["notice"] = {}


# ---------------------------------------------------------------------------
# The rules
# ---------------------------------------------------------------------------


def stable_plan(
    manifest: dict, plat: str, running: str = __version__
) -> app_update.Plan:
    """What to download, by app_update.plan_from's own checks, for a stable
    release newer than the running version. The published version is three
    numbers and nothing else, and its installer sits in that version's own
    release on the release host (app_update.automatic_source_refusal), so
    a release candidate is never taken. A computer that is running a release candidate ("2.35.0-rc.1")
    takes the release it is a candidate for, and nothing older."""
    match = _BASE.match(str(running or "").strip().lstrip("vV"))
    if not match:
        raise app_update.UpdateRefused(
            "version", "This copy's own version could not be read."
        )
    base, rest = match.group(1), match.group(2)
    if not rest:
        return app_update.plan_from(manifest, plat, base, automatic=True)
    published = str(manifest.get("version", "")).strip()
    if not app_update.is_version(published):
        raise app_update.UpdateRefused(
            "version", "The published version could not be read."
        )
    if app_update.newer(base, published):
        raise app_update.UpdateRefused(
            "version",
            f"The published version, {published}, is older than this one, {running}.",
        )
    # not older than the release this copy is a candidate for: plan_from's
    # own "newer than" is asked against the release before it
    return app_update.plan_from(manifest, plat, "0.0.0", automatic=True)


def takes(version: str, running: str = __version__) -> bool:
    """Whether ``version`` is one this copy would move to: newer than the
    running release, or, on a release candidate, not older than the release
    it is a candidate for. Never an older version, whatever a file says."""
    match = _BASE.match(str(running or "").strip().lstrip("vV"))
    if not match or not app_update.is_version(version or ""):
        return False
    base, rest = match.group(1), match.group(2)
    if rest:
        return not app_update.newer(base, version)
    return app_update.newer(version, base)


def note_seen(state: dict, version: str, now: datetime) -> datetime:
    """When THIS install first saw ``version``; now, the first time. A time
    kept from a clock that has since been set back (it lies in the future)
    is replaced by now: the wait starts again, it is never cut short."""
    seen = state.setdefault("first_seen", {})
    kept = _when(seen.get(version))
    if kept is None or kept > now + _CLOCK_SLACK:
        seen[version] = _iso(now)
        kept = _when(seen[version])
    # one version is waited on at a time; older ones need no record
    for other in list(seen):
        if other != version and not app_update.newer(other, version):
            del seen[other]
    return kept


def waited(state: dict, version: str, now: datetime) -> bool:
    """WAIT has passed since this install first saw ``version``."""
    kept = _when((state.get("first_seen") or {}).get(version))
    return kept is not None and now - kept >= WAIT


def ready_at(state: dict, version: str) -> datetime | None:
    kept = _when((state.get("first_seen") or {}).get(version))
    return None if kept is None else kept + WAIT


def mark_failed(state: dict, version: str, reason: str, now: datetime) -> None:
    """An install of ``version`` failed: it is never tried again by itself."""
    state.setdefault("failed_versions", {})[version] = {
        "at": _iso(now),
        "reason": str(reason or "")[:500],
    }


def has_failed(state: dict, version: str) -> bool:
    return version in (state.get("failed_versions") or {})


def note_download_failure(state: dict, version: str, night: str) -> bool:
    """A download (or its verification) failed on ``night``. True once it
    has failed on DOWNLOAD_NIGHTS different nights: the caller then tells
    an administrator, and download_given_up stays True for this version."""
    kept = state.get("download") or {}
    if kept.get("version") != version:
        kept = {"version": version, "nights": [], "gave_up": False}
    nights = [n for n in kept.get("nights") or [] if isinstance(n, str)]
    if night not in nights:
        nights.append(night)
    kept["nights"] = nights
    kept["gave_up"] = len(nights) >= DOWNLOAD_NIGHTS
    state["download"] = kept
    return kept["gave_up"]


def download_given_up(state: dict, version: str) -> bool:
    kept = state.get("download") or {}
    return kept.get("version") == version and kept.get("gave_up") is True


def clear_download_failures(state: dict) -> None:
    state["download"] = {}


def next_step(state: dict, version: str, now: datetime) -> str:
    """What the rules allow for the published ``version`` now:

    "failed-before"  its install failed once; never again by itself
    "gave-up"        its download failed on DOWNLOAD_NIGHTS nights
    "wait"           WAIT has not passed since this install first saw it
    "download"       nothing verified is staged for it yet
    "ready"          it is staged; it may be installed when the time comes
    """
    if has_failed(state, version):
        return "failed-before"
    if download_given_up(state, version):
        return "gave-up"
    note_seen(state, version, now)
    if not waited(state, version, now):
        return "wait"
    if (state.get("staged") or {}).get("version") != version:
        return "download"
    return "ready"


def window_night(now_local: datetime, hour: int) -> str | None:
    """The night ``now_local`` (the computer's own wall clock) falls in:
    the date the window opened on, "2027-01-02", while the clock is inside
    the WINDOW_HOURS after ``hour``; None outside it. A window opened late
    in the evening runs past midnight and keeps the evening's date."""
    naive = now_local.replace(tzinfo=None)
    for back in (0, 1):
        day = naive.date() - timedelta(days=back)
        opened = datetime(day.year, day.month, day.day, hour)
        if opened <= naive < opened + timedelta(hours=WINDOW_HOURS):
            return day.isoformat()
    return None


def is_quiet(in_flight: int, seconds_since_activity: float | None) -> bool:
    """No request in flight, and no signed-in request for QUIET_SECONDS
    (None: none since the server started, which counts from its start)."""
    if in_flight > 0:
        return False
    return seconds_since_activity is None or seconds_since_activity >= QUIET_SECONDS


def note_night(state: dict, night: str, *, busy: bool) -> bool:
    """The window of ``night`` is over for this install (an attempt was
    made, or the server was never quiet). True when it has now been busy
    BUSY_NIGHTS_NOTICE nights in a row."""
    if not _NIGHT.match(night or ""):
        return False
    if state.get("night") == night:
        return False
    state["night"] = night
    state["busy_nights"] = int(state.get("busy_nights") or 0) + 1 if busy else 0
    return busy and state["busy_nights"] >= BUSY_NIGHTS_NOTICE


def night_done(state: dict, night: str) -> bool:
    return bool(night) and state.get("night") == night


def pending_lost(state: dict, now: datetime) -> bool:
    """An install was handed over, and PENDING_LOST_AFTER later nothing has
    reported how it ended. A start that lies in the future (the clock was
    set back while the install was under way) is not that: the start is
    moved to now in ``state``, for the caller to save, so the wait counts
    again from the clock as it is and never lasts for ever."""
    started = _when((state.get("pending") or {}).get("started_at"))
    if started is None:
        return False
    if started > now + _CLOCK_SLACK:
        state["pending"]["started_at"] = _iso(now)
        return False
    return now - started >= PENDING_LOST_AFTER


def overtaken(running: str, version: str, from_version: str = "") -> bool:
    """Whether the copy now running is past the install of ``version`` that
    was under way: it is not the version that install started from, not
    ``version`` itself, and not older than ``version``. A person installed
    something newer by hand meanwhile; the install did not fail."""
    if running in (version, from_version):
        return False
    match = _BASE.match(str(running or "").strip().lstrip("vV"))
    if not match or not app_update.is_version(version or ""):
        return False
    return not app_update.newer(version, match.group(1))


# ---------------------------------------------------------------------------
# The staging folder and the staged installer
# ---------------------------------------------------------------------------


def _is_plain_dir(path: Path) -> bool:
    """A real folder, not something that leads elsewhere. A Windows
    junction is a directory to lstat and is not a symlink, so any reparse
    point is refused by its attribute (Windows only; 0 elsewhere)."""
    try:
        found = os.lstat(path)
    except OSError:
        return False
    if getattr(found, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return False
    return stat.S_ISDIR(found.st_mode) and not path.is_symlink()


def ensure_stage_dir(stage: Path, make_private: Callable[[Path], None] | None = None):
    """The staging folder, for this account only. ``make_private`` is the
    Windows server's own step (auto_update_windows.make_private_dir: SYSTEM
    and Administrators, nobody else, checked after). Without it: mode 0700
    on macOS, and on a Windows desktop the person's own profile folder,
    which other ordinary users cannot write to. A folder that is a link to
    somewhere else is refused."""
    if make_private is not None:
        make_private(stage)
    else:
        stage.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name == "posix":
            os.chmod(stage, 0o700)
    if not _is_plain_dir(stage):
        raise app_update.UpdateRefused(
            "download", "The folder updates are kept in is not a plain folder."
        )


def staged_path(stage: Path, plat: str) -> Path:
    return stage / app_update.INSTALLER_NAMES[plat]


def discard_staged(stage: Path, state: dict) -> None:
    """Remove the staged installer and anything a download left part-way."""
    state["staged"] = {}
    try:
        children = list(stage.iterdir())
    except OSError:
        return
    names = set(app_update.INSTALLER_NAMES.values())
    for child in children:
        if child.name in names and not child.is_dir():
            try:
                child.unlink()
            except OSError:
                pass
        elif child.name.startswith("incoming-") and _is_plain_dir(child):
            shutil.rmtree(child, ignore_errors=True)


def stage_installer(
    plan: app_update.Plan,
    stage: Path,
    state: dict,
    now: datetime,
    *,
    fetch_file: Callable | None = None,
    check: Callable | None = None,
    make_private: Callable[[Path], None] | None = None,
) -> Path:
    """Download ``plan``'s installer, verify it (every check Update now
    runs) and keep it in the staging folder under its fixed name. Raises
    app_update.UpdateRefused, with nothing left behind, when the download
    or any check fails. The steps default to app_update's own."""
    fetch_file = fetch_file or app_update.download
    check = check or app_update.verify
    ensure_stage_dir(stage, make_private)
    discard_staged(stage, state)
    incoming = stage / f"incoming-{secrets.token_hex(6)}"
    incoming.mkdir(mode=0o700)
    name = app_update.INSTALLER_NAMES[plan.plat]
    try:
        part = incoming / name
        fetch_file(plan, part, app_update.Job(who="automatic update"))
        check(part, plan)
        if os.name == "posix":
            os.chmod(part, 0o600)
        final = stage / name
        size = part.stat().st_size
        os.replace(part, final)
    finally:
        shutil.rmtree(incoming, ignore_errors=True)
    state["staged"] = {
        "version": plan.version,
        "sha256": plan.sha256,
        "url": plan.url,
        "plat": plan.plat,
        "size": size,
        "at": _iso(now),
        # when the published list last named this version (the plan was
        # read from it for this download); the desktop app's background
        # check says so again each time it finds it still named
        "confirmed_at": _iso(now),
    }
    return final


def staged_plan(state: dict) -> app_update.Plan | None:
    """The plan the staged file was verified against, as kept, when every
    part of it still reads as one (a version, a SHA-256, an address in
    that version's own release on the release host)."""
    kept = state.get("staged") or {}
    version, sha = kept.get("version"), kept.get("sha256")
    plat, url = kept.get("plat"), kept.get("url")
    if not app_update.is_version(version or "") or plat not in (
        app_update.INSTALLER_NAMES
    ):
        return None
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
        return None
    if app_update.address_refusal(url, plat) or app_update.automatic_source_refusal(
        url, version
    ):
        return None
    return app_update.Plan(
        version=version, url=url, sha256=sha, plat=plat, automatic=True
    )


def reverify_staged(
    stage: Path,
    state: dict,
    expected: app_update.Plan,
    *,
    check: Callable | None = None,
    running: str = __version__,
) -> Path:
    """Immediately before the staged installer is used: it is still a plain
    file in a plain folder, the size that was kept, for a version newer
    than the running one, and it passes every check again (SHA-256,
    signature, signer, its own version) against ``expected``: the plan read
    from the manifest now, or, where the manifest cannot be asked (the
    desktop app closing), the kept one. Any doubt removes it and raises
    UpdateRefused("staged"): a file that was swapped after it was verified
    is never run."""
    check = check or app_update.verify
    kept = staged_plan(state)
    path = staged_path(stage, expected.plat)
    try:
        if not takes(expected.version, running):
            raise app_update.UpdateRefused(
                "staged", "The staged version is not newer than this one."
            )
        if kept is None or kept.version != expected.version:
            raise app_update.UpdateRefused("staged", "Nothing verified is staged.")
        if kept.sha256 != expected.sha256 or kept.plat != expected.plat:
            raise app_update.UpdateRefused(
                "staged", "The published file changed after it was staged."
            )
        if not _is_plain_dir(stage):
            raise app_update.UpdateRefused("staged", "The staging folder is gone.")
        try:
            info = os.lstat(path)
        except OSError:
            raise app_update.UpdateRefused(
                "staged", "The staged installer is gone."
            ) from None
        if not stat.S_ISREG(info.st_mode) or info.st_size != (
            state.get("staged") or {}
        ).get("size"):
            raise app_update.UpdateRefused(
                "staged", "The staged installer is not the file that was verified."
            )
        try:
            check(path, expected)
        except app_update.UpdateRefused as refused:
            raise app_update.UpdateRefused(
                "staged",
                "The staged installer no longer passes its checks: " + refused.sentence,
            ) from None
    except app_update.UpdateRefused:
        discard_staged(stage, state)
        raise
    return path


def confirm_staged(state: dict, now: datetime) -> None:
    """The published list names the staged version, now."""
    if (state.get("staged") or {}).get("version"):
        state["staged"]["confirmed_at"] = _iso(now)


def staged_confirmed_within(state: dict, now: datetime, age: timedelta) -> bool:
    """Whether the published list named the staged version within ``age``
    before ``now``. A time that lies in the future (the clock was set back)
    is no answer."""
    kept = _when((state.get("staged") or {}).get("confirmed_at"))
    return kept is not None and -_CLOCK_SLACK <= now - kept < age


def still_published(state: dict, plan: app_update.Plan | None) -> bool:
    """Whether ``plan``, read from the published list now (None: the list
    names nothing this copy would take), is the one the staged file was
    verified against: the same version and the same file."""
    kept = state.get("staged") or {}
    return (
        plan is not None
        and kept.get("version") == plan.version
        and kept.get("sha256") == plan.sha256
    )


def night_of(moment: datetime) -> str:
    """The desktop app has no window: its "night" is the calendar day."""
    return date(moment.year, moment.month, moment.day).isoformat()
