# ============================================================================
# Automatic updates (#1991): the choice, its audit lines and the notice
#
# The choice belongs to the computer, not to one company: it is kept in a
# file beside the install (auto_update.Places), so the launcher can read it
# with no company open, and on a server that serves several companies it is
# one choice for the server. An administrator of any company the server
# serves may change it; the change is written to the Audit Log of every
# company the server serves, and so is every attempt and every result.
#
# The routes (app/routes/system.py) decide who may ask. Nothing here is
# reachable by an API token.
# ============================================================================

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone

from app import __version__
from app.services import auto_update, auto_update_host

logger = logging.getLogger(__name__)

AUDIT_TABLE = "app_updates"
ACTION_SETTING = "SETTING"
ACTION_AUTOMATIC = "AUTO"
AUTOMATIC_USER = "automatic update"

# One reader-writer of the state file at a time within this process (the
# routes and the update thread).
STATE_LOCK = threading.RLock()

NOT_OFFERED = "Automatic updates are not offered on this install."
RECORD_IN_USE = (
    "The record of automatic updates is in use right now, so nothing was "
    "changed. Try again in a moment."
)


class Refused(Exception):
    def __init__(self, sentence: str, status: int = 409):
        super().__init__(sentence)
        self.sentence = sentence
        self.status = status


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Every company this server serves
# ---------------------------------------------------------------------------


def served_files() -> list:
    """The company the server was started for (None), then every other
    company a Server Edition server serves. The desktop app, and a server
    with one company, have the one."""
    from app.services import firm_window, served_companies

    # the window on a firm's install starts on a file that is no company
    files: list = [] if firm_window.on() else [None]
    try:
        if served_companies.enabled():
            started = served_companies.started_file()
            files += [
                row["file"]
                for row in served_companies.listed()
                if row["file"] != started
            ]
    except Exception:
        logger.exception("Could not read the list of served companies")
    return files


def files_to_back_up() -> tuple[list, list[dict]]:
    """served_files for the backups before an update, which must not take a
    list they cannot read for a short one: (the files, the rows that
    already failed). An unreadable list backs up nothing and fails; an entry
    whose file name is not one fails by itself. A server that keeps no list
    (or is not a Server Edition host on SQLite files) has the one company
    it was started for."""
    import os

    from app.services import company_service, served_companies

    from app.services import firm_window

    # the window on a firm's install (#1961) serves the list as a server
    # does, and starts on a file that is no company
    firm = firm_window.on()
    files: list = [] if firm else [None]
    if not firm and (
        os.environ.get("SLOWBOOKS_SERVER_MODE") != "1"
        or not served_companies.DATABASE_URL.startswith("sqlite:///")
    ):
        return files, []
    try:
        manifest = company_service.read_manifest_strict()
    except company_service.ManifestUnreadable:
        logger.exception("The company list could not be read before the update")
        failed = "it could not be read, so no company was backed up"
        return [], [{"company": "the company list", "failed": failed}]
    if manifest is None:
        return files, []
    rows, failed = [], []
    for entry in manifest["companies"]:
        filename = entry.get("file")
        safe = (
            company_service.safe_company_filename(filename)
            if isinstance(filename, str)
            else None
        )
        if safe is None:
            shown = str(entry.get("name") or filename or "a company")[:80]
            failed.append(
                {
                    "company": shown,
                    "failed": "its file name is not one a company file can have",
                }
            )
        elif safe not in rows:
            rows.append(safe)
    if firm or len(rows) > 1:  # served_companies.enabled()
        started = served_companies.started_file()
        files += [name for name in rows if name != started]
    return files, failed


def audit_everywhere(
    action: str, new_values: dict, username: str, old_values: dict | None = None
) -> int:
    """One Audit Log line in every served company; how many were written.
    A company that cannot be opened now (its file is locked, or missing)
    is skipped and logged: one company never keeps the line from the
    others."""
    from app import database
    from app.services.audit import log_event

    written = 0
    for filename in served_files():
        try:
            with database.use_company(filename):
                db = database.SessionLocal()
                try:
                    db.info["acting_username"] = username
                    log_event(
                        db,
                        table_name=AUDIT_TABLE,
                        record_id=0,
                        action=action,
                        old_values=old_values,
                        new_values=new_values,
                        source=(
                            "admin" if action == ACTION_SETTING else AUTOMATIC_USER
                        ),
                        username=username,
                    )
                    db.commit()
                    written += 1
                finally:
                    db.close()
        except Exception:
            logger.exception(
                "Could not write the update's audit line in %s",
                filename or "the started company",
            )
    return written


def audit_attempt(entry: dict, from_version: str = __version__) -> int:
    """The audit line for one auto_update.record_attempt entry."""
    return audit_everywhere(
        ACTION_AUTOMATIC,
        {
            "from_version": from_version,
            "to_version": entry.get("version", ""),
            "step": entry.get("step", ""),
            "result": entry.get("result", ""),
            "detail": entry.get("detail", ""),
        },
        AUTOMATIC_USER,
    )


# ---------------------------------------------------------------------------
# The choice
# ---------------------------------------------------------------------------


def describe(install: auto_update_host.Install, admin: bool) -> dict:
    """What the Settings screen shows. Everyone who may open Settings reads
    whether it is offered and why not; the notice and the last result are
    an administrator's."""
    out = {
        "offered": install.offered,
        "kind": install.kind,
        "mode": install.mode,
        "reason": install.reason,
        "enabled": False,
        "hour": auto_update.DEFAULT_HOUR,
        "how": auto_update_host.how_it_works(install),
        "notice": None,
        "status": "",
    }
    if not install.offered or install.places is None:
        return out
    settings = auto_update.load_settings(install.places.settings)
    out.update(settings)
    out["how"] = auto_update_host.how_it_works(install, settings["hour"])
    if admin:
        try:
            with STATE_LOCK:
                # a page load only reads: it never sets a file aside
                state = auto_update.load_state(install.places.state, repair=False)
        except auto_update.StateBusy:
            # in use just now: the page is answered without it
            return out
        out["notice"] = _with_link(auto_update.notice(state))
        out["status"] = status_line(state, settings, _now())
    return out


RELEASE_NOTES = "https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/tag/v"


def _with_link(found: dict | None) -> dict | None:
    """The notice with its way forward: the release's own notes after an
    install, the download page after anything else. Both are this module's
    own addresses; the version in one is three numbers or it is left out."""
    from app.services import app_update

    if found is None:
        return None
    version = found.get("version") or ""
    if found.get("kind") == "installed" and app_update.is_version(version):
        found["link"] = RELEASE_NOTES + version
        found["link_text"] = "See what changed"
    elif found.get("kind") not in ("installed", "record"):
        found["link"] = app_update.DOWNLOAD_PAGE
        found["link_text"] = "Download it from the website instead"
    return found


def _last_result_line(state: dict) -> str:
    """How the last automatic install ended, and when."""
    last = state.get("last_result") or {}
    version, day = last.get("to_version"), str(last.get("at") or "")[:10]
    if not version or not day:
        return ""
    if last.get("outcome") == "installed":
        return f"Version {version} was installed automatically on {day}."
    if last.get("migrated") and not last.get("restored"):
        return (
            f"The automatic update to version {version} on {day} did not finish, "
            "and the new version was left in place."
        )
    return (
        f"The automatic update to version {version} on {day} did not finish. "
        "It will not be tried again by itself."
    )


def status_line(state: dict, settings: dict, now: datetime) -> str:
    """One sentence on where things stand, for an administrator. How the
    last install ended is said whether or not the choice is still on."""
    if not settings.get("enabled"):
        return _last_result_line(state)
    if state.get("pending"):
        version = state["pending"].get("to_version", "")
        return f"Version {version} is being installed."
    staged = (state.get("staged") or {}).get("version")
    if staged:
        return f"Version {staged} is downloaded, checked and waiting to be installed."
    for version in sorted(state.get("first_seen") or {}):
        if auto_update.has_failed(state, version):
            continue
        if not auto_update.takes(version):
            continue
        ready = auto_update.ready_at(state, version)
        if ready is not None and ready > now:
            return (
                f"Version {version} is out. It will be downloaded on or after "
                f"{ready.date().isoformat()}."
            )
    return _last_result_line(state)


def save(
    install: auto_update_host.Install,
    enabled: bool,
    hour,
    who: str,
    *,
    win=None,
    now: datetime | None = None,
) -> dict:
    """An administrator's change. On a server the folder is first made for
    SYSTEM and Administrators alone (``win.make_private_dir``); a folder
    that cannot be made so refuses the change. The change is written to
    the Audit Log of every served company."""
    if not install.offered or install.places is None:
        raise Refused(install.reason or NOT_OFFERED, 409)
    now = now or _now()
    places = install.places
    before = auto_update.load_settings(places.settings)
    state = None
    if enabled is True and not before["enabled"]:
        # read before anything is saved: a record in use just now refuses
        # the change whole, rather than saving half of it
        try:
            with STATE_LOCK:
                state = auto_update.load_state(places.state, repair=False)
        except auto_update.StateBusy:
            raise Refused(RECORD_IN_USE, 409) from None
    if install.kind == "server":
        try:
            win.make_private_dir(places.home)
        except OSError:
            logger.exception("The update folder could not be made private")
            raise Refused(auto_update_host.SERVER_FOLDER_OPEN, 409) from None
    else:
        places.home.mkdir(parents=True, exist_ok=True)
    try:
        after = auto_update.save_settings(places.settings, enabled, hour, who, now)
    except auto_update.SettingRefused as exc:
        raise Refused(str(exc), 422) from None
    if after["enabled"] and not before["enabled"]:
        # turning it on again is the administrator's "try again" for a
        # download that was given up on; a failed install stays failed
        with STATE_LOCK:
            try:
                state = auto_update.load_state(places.state)
            except auto_update.StateBusy:
                state = {}
            # never while an install is under way: its own report is
            # written into the same file from outside this process
            if state.get("download") and not state.get("pending"):
                auto_update.clear_download_failures(state)
                auto_update.save_state(places.state, state)
    if after != before:
        audit_everywhere(ACTION_SETTING, after, who, old_values=before)
    return describe(install, admin=True)


def dismiss(install: auto_update_host.Install) -> dict:
    """An administrator has read the notice."""
    if install.offered and install.places is not None:
        with STATE_LOCK:
            try:
                state = auto_update.load_state(install.places.state)
            except auto_update.StateBusy:
                state = {}  # in use just now: the notice stays
            # not while an install is under way (see save): it can be
            # dismissed when that has reported
            if auto_update.notice(state) and not state.get("pending"):
                auto_update.dismiss_notice(state)
                auto_update.save_state(install.places.state, state)
    return describe(install, admin=True)
