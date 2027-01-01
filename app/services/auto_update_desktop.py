# ============================================================================
# Automatic updates (#1991): the desktop app
#
# Two processes take part, never at the same time:
#
#   the server inside the app (this build's own, started by the launcher)
#     - at its start: says how the last install ended (resolve), and writes
#       the Audit Log lines for what the launcher did while no server ran
#     - in the background: once the choice is on and a version has been out
#       for its three days, downloads the installer, verifies it and keeps
#       it in the staging folder (Stager)
#
#   the launcher, with no server running (after the window closed and the
#   backup at close ran, or at the next start if that was missed)
#     - verifies the staged file again, every check
#     - copies every company file into the backups folder
#     - Windows, installed for one person: runs the installer with no windows
#     - Windows, installed for everyone: asks first, because Windows will ask
#       for an administrator's permission
#     - macOS: opens the disk image and asks the person to drag the app over;
#       nothing is replaced for them
#
# The steps that touch the computer (the installer, the held file, the
# question, the disk image) are handed in, and the tests hand in stand-ins.
# ============================================================================

from __future__ import annotations

import copy
import logging
import os
import re
import shutil
import threading
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import httpx

from app import __version__
from app.services import app_update, auto_update, auto_update_host, auto_update_lock

logger = logging.getLogger(__name__)

BACKUP_TAG = "before-update"
INSTALL_LOG = "install.log"

# The switches the Windows installer is run with. /RELAUNCH (this app's own,
# packaging/windows/SlowBooksPro.iss) opens the app again afterwards: used
# at a start, never at a close.
SILENT = ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
FOR_ME = "/CURRENTUSER"
FOR_EVERYONE = "/ALLUSERS"
RELAUNCH = "/RELAUNCH"

# How long the launcher stays, holding the installer's file, for the
# installer to finish (the installer ends the launcher itself on the way).
INSTALL_WAIT_SECONDS = 15 * 60
# An install started this recently may still be running: say nothing yet.
SETTLE = timedelta(minutes=5)
# The background check: shortly after the app opens, then every few hours.
FIRST_CHECK_SECONDS = 120
CHECK_EVERY_SECONDS = 4 * 60 * 60
# The launcher installs what is staged only while the published list still
# names it: the background check said so within this long, or the launcher
# asks the list itself, with a short wait (a person is closing or opening
# the app), and leaves the update for another close when it gets no answer.
LIST_FRESH = timedelta(hours=24)
LIST_TIMEOUT = httpx.Timeout(10.0, connect=5.0)
WITHDRAWN = "The published list no longer names this version; it was not installed."


# ---------------------------------------------------------------------------
# Before installing: a copy of every company file, with no server running
# ---------------------------------------------------------------------------


def copy_company_file(path: Path, folder: Path, now: datetime | None = None) -> dict:
    """One company file copied into the backups folder under a backup's
    name ("<company>_<date>_<time>-before-update.db"). Nothing has the file
    open. A file that was closed cleanly is copied as it lies (an encrypted
    one stays encrypted under its own key); one with changes still in its
    journal is copied through SQLite, which needs its key when it is
    encrypted. {"company", "made" | "failed" | "skipped"}; never raises."""
    from app.services import backup_service, company_file

    shown = path.name
    if not path.is_file():
        return {"company": shown, "skipped": "its file is not there"}
    slug = re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-")[:60].strip("-")
    slug = slug or "company"
    stamp = (now or datetime.now()).strftime("%Y%m%d_%H%M%S")
    base = f"{slug}_{stamp}-{BACKUP_TAG}"
    name, n = f"{base}.db", 2
    try:
        folder.mkdir(parents=True, exist_ok=True)
        while (folder / name).exists():
            name, n = f"{base}-{n}.db", n + 1
        partial = folder / backup_service.staging_name(name)
        wal = path.with_name(path.name + "-wal")
        try:
            if wal.exists() and wal.stat().st_size > 0:
                key = None
                if company_file.is_encrypted_file(path):
                    key = company_file.install_key()
                    if key is None:
                        return {
                            "company": shown,
                            "failed": "it was not closed cleanly and is locked",
                        }
                with closing(company_file.connect_raw(path, key)) as source, closing(
                    company_file.connect_raw(partial, key)
                ) as dest:
                    source.backup(dest)
            else:
                shutil.copyfile(path, partial)
            if os.name == "posix":
                os.chmod(partial, 0o600)
            os.replace(partial, folder / name)
        finally:
            partial.unlink(missing_ok=True)
    except Exception:
        logger.exception("Could not copy %s before the update", shown)
        return {"company": shown, "failed": "its file could not be copied"}
    return {"company": shown, "made": name}


LIST_UNREADABLE = "it could not be read, so no company was copied"
LIST_MISSING = "it is missing, and there are company files"
NOT_A_FILE_NAME = "its file name is not one a company file can have"


def backup_listed_companies(already=frozenset()) -> list[dict]:
    """copy_company_file for every company in this install's list. It fails
    closed: a list that cannot be read, a list that is missing while there
    are company files, and an entry whose file name is not one, are each a
    failed row, and the caller installs nothing. No list and no company
    file is "no companies yet": nothing to copy. ``already`` names the
    company files ("company" of an earlier row) copied for this version
    earlier today, by a close that then stopped on another company: they
    are not copied again and have no row."""
    from app.services import company_service, storage

    try:
        manifest = company_service.read_manifest_strict()
    except company_service.ManifestUnreadable:
        logger.exception("The company list could not be read before the update")
        return [{"company": "the company list", "failed": LIST_UNREADABLE}]
    if manifest is None:
        try:
            files = any(company_service.companies_dir().glob("*.db"))
        except OSError:
            files = True
        if files:
            return [{"company": "the company list", "failed": LIST_MISSING}]
        return []
    folder = storage.backups_root()
    results = []
    for entry in manifest["companies"]:
        filename = entry.get("file")
        path = (
            company_service.company_db_path(filename)
            if isinstance(filename, str)
            else None
        )
        if path is None:
            shown = str(entry.get("name") or filename or "a company")[:80]
            results.append({"company": shown, "failed": NOT_A_FILE_NAME})
            continue
        if path.name in already:
            continue
        results.append(copy_company_file(path, folder))
    return results


# ---------------------------------------------------------------------------
# With no server running: install (Windows) or hand over (macOS)
# ---------------------------------------------------------------------------


def installer_arguments(mode: str, log: Path, relaunch: bool) -> tuple[str, ...]:
    """The fixed switches: nothing from the network or a company is in them."""
    who = FOR_ME if mode == "at-close" else FOR_EVERYONE
    arguments = (*SILENT, who, f"/LOG={log}")
    return (*arguments, RELAUNCH) if relaunch else arguments


def ask_text(version: str) -> str:
    return (
        f"SlowBooks Pro {version} is downloaded and checked, and ready to install.\n\n"
        "Install it now? SlowBooks Pro is installed for everyone on this "
        "computer, so Windows will ask for an administrator's permission. "
        "A copy of every company file is made first."
    )


def mac_text(version: str) -> str:
    return (
        f"SlowBooks Pro {version} is downloaded and checked. Its disk image "
        "is open: drag SlowBooks Pro onto the Applications folder and choose "
        "Replace. A copy of every company file was made first."
    )


GONE = "The staged installer was no longer there; it will be downloaded again."
BACKUPS_BROKE = "the copies could not be made"


def _unplanned(exc: BaseException) -> str:
    """Words for a failure nobody planned for: what kind, never its text
    (which may hold a path)."""
    return f"It could not be done ({type(exc).__name__})."


def _day(now: datetime) -> str:
    return now.astimezone().date().isoformat()


def _note(state: dict, now, version, step, result, detail="") -> None:
    """An attempt made while no server runs: its Audit Log line is written
    by the server at its next start (flush_audit)."""
    entry = auto_update.record_attempt(state, now, version, step, result, detail)
    entry["audited"] = False


class Closed:
    """What the launcher does with no server running. ``when`` is "close"
    or "start". Returns a word for what happened; "installing" means the
    installer is running or has finished, and the launcher must exit
    without opening the app."""

    def __init__(
        self,
        install: auto_update_host.Install,
        *,
        clock: Callable[[], datetime],
        backups: Callable[[], list],
        start_installer: Callable | None = None,
        hold: Callable | None = None,
        ask: Callable[[str], bool] | None = None,
        open_image: Callable | None = None,
        tell: Callable[[str], None] | None = None,
        check: Callable | None = None,
        fetch: Callable[[], dict] | None = None,
        alone: Callable[[], bool] | None = None,
        running: str = __version__,
        wait_seconds: float = INSTALL_WAIT_SECONDS,
    ):
        self.fetch = fetch
        # whether this is the only copy of the app running for this person
        # (auto_update_lock.Copies.alone); None in tests that have one copy
        self.alone = alone
        self.install = install
        self.places = install.places
        self.clock = clock
        self.backups = backups
        self.start_installer = start_installer
        self.hold = hold
        self.ask = ask
        self.open_image = open_image
        self.tell = tell
        self.check = check
        self.running = running
        self.wait_seconds = wait_seconds

    def run(self, when: str) -> str:
        if not self.install.offered or self.places is None:
            return "not-offered"
        settings = auto_update.load_settings(self.places.settings)
        if not settings["enabled"]:
            return "off"
        # Another copy of the app is running (on another data folder): its
        # server is up, and the record and the staged file are as much its
        # own. Nothing is installed, read or written here; the last copy
        # to close installs. A question with no answer is the same.
        if self.alone is not None:
            try:
                alone = self.alone()
            except Exception:
                logger.exception("Could not tell whether another copy is running")
                alone = False
            if not alone:
                return "another-copy"
        try:
            state = auto_update.load_state(self.places.state)
        except auto_update.StateBusy:
            return "state-busy"  # in use just now: another close
        try:
            return self._run(state, when)
        except Exception as exc:
            # Anything nobody planned for is a failed try like any other:
            # counted, and after DOWNLOAD_NIGHTS days an administrator is
            # told. It never stalls with no notice.
            logger.exception("The automatic update step failed")
            now = self.clock()
            version = str((state.get("staged") or {}).get("version") or "")
            if not state.get("pending") and version:
                _note(state, now, version, "install", "failed", _unplanned(exc))
                self._not_today(state, version, _day(now))
            return "error"
        finally:
            # The lines owed to the Audit Log name the version that wrote
            # them: by the time the server writes them, the new version
            # may be the one running and the install under way cleared.
            for entry in state.get("attempts") or []:
                if entry.get("audited") is False:
                    entry.setdefault("from_version", self.running)
            auto_update.save_state(self.places.state, state)

    def _run(self, state: dict, when: str) -> str:
        now = self.clock()
        if state.get("pending"):
            return "pending"  # the server says how it ended, at its start
        staged = auto_update.staged_plan(state)
        if staged is None:
            return "nothing"
        version = staged.version
        if not auto_update.takes(version, self.running):
            auto_update.discard_staged(self.places.stage, state)
            return "nothing"
        step = auto_update.next_step(state, version, now)
        if step != "ready":
            if step == "failed-before":
                auto_update.discard_staged(self.places.stage, state)
            return step
        mode = self.install.mode
        today = _day(now)
        if mode == "mac-prepare" and when != "close":
            return "at-close"  # never while the app is about to open
        if mode != "at-close" and state.get("declined") == f"{version} {today}":
            return "asked-today"  # asked once a day, not at every close
        word = self._still_published(state, staged, now)
        if word:
            return word

        where = auto_update.staged_path(self.places.stage, staged.plat)
        if not os.path.lexists(where):
            # gone (cleared away by a clean-up tool, say): not a failed
            # try; the record is dropped so that it is downloaded again
            auto_update.discard_staged(self.places.stage, state)
            _note(state, now, version, "verify", "gone", GONE)
            return "staged-gone"

        held = None
        try:
            try:
                # held first, so the file that is checked is the file that runs
                if self.hold is not None:
                    held = self.hold(where)
                path = auto_update.reverify_staged(
                    self.places.stage,
                    state,
                    staged,
                    check=self.check,
                    running=self.running,
                )
            except app_update.UpdateRefused as refused:
                if held is not None:
                    held.close()
                    held = None
                auto_update.discard_staged(self.places.stage, state)
                _note(state, now, version, "verify", "failed", refused.sentence)
                self._not_today(state, version, today)
                return "staged-refused"
            except Exception as exc:
                # it could not be held or checked at all (another program
                # has it open, a system tool did not answer): a failed try,
                # and the file is kept for the next one
                logger.exception("The staged installer could not be checked")
                _note(state, now, version, "verify", "failed", _unplanned(exc))
                self._not_today(state, version, today)
                return "verify-failed"

            if mode == "at-close-ask":
                if self.ask is None or not self.ask(ask_text(version)):
                    state["declined"] = f"{version} {today}"
                    return "declined"

            word = self._copies(state, now, version, today, mode)
            if word:
                return word

            if mode == "mac-prepare":
                return self._hand_to_the_person(state, now, version, path, today)
            return self._install(state, now, version, path, mode, when)
        finally:
            if held is not None:
                held.close()

    def _copies(self, state: dict, now, version: str, today: str, mode: str) -> str:
        """The copy of every company file before the update; "" when they
        are made (or were), "backup-failed" when one could not be.

        Made once: ``backed_up`` in the record says for which version, on
        which day, which company files, and whether every one was copied.
        On a Mac the disk image is offered day after day until the person
        drags it over, and one whole run is enough for that version. On
        Windows the install follows at once, so the copies are the day's
        own; what a close that stopped on one company had already copied
        that day is not copied again."""
        done = state.get("backed_up") or {}
        if done.get("version") != version:
            done = {}
        if mode == "mac-prepare" and done.get("complete"):
            return ""
        already = frozenset(
            str(name)
            for name in done.get("companies") or []
            if done.get("day") == today
        )
        try:
            made = self.backups(already)
        except Exception:
            logger.exception("The copies before the update failed")
            made = [{"company": "every company", "failed": BACKUPS_BROKE}]
        failed = [r for r in made if r.get("failed")]
        copied = already | {str(r["company"]) for r in made if r.get("made")}
        state["backed_up"] = {
            "version": version,
            "day": today,
            "companies": sorted(copied),
            "complete": not failed,
        }
        if failed:
            detail = "; ".join(f"{r['company']}: {r['failed']}" for r in failed)
            _note(state, now, version, "backup", "failed", detail)
            self._not_today(state, version, today)
            return "backup-failed"
        names = ", ".join(r["made"] for r in made if r.get("made"))
        if already and not names:
            names = "every company file was already copied today"
        _note(state, now, version, "backup", "made", names)
        return ""

    def _still_published(self, state: dict, staged, now: datetime) -> str:
        """Empty when the published list still names the staged version:
        the background check said so within LIST_FRESH, or the list says so
        now. "list-unreachable": it could not be asked, and the update is
        left for another close (not a failed try: nothing is counted and
        nobody is told). "withdrawn": it names something else, or nothing
        newer than this copy; the staged file is removed."""
        if auto_update.staged_confirmed_within(state, now, LIST_FRESH):
            return ""
        if self.fetch is None:
            return "list-unreachable"
        try:
            manifest = self.fetch()
        except Exception:
            return "list-unreachable"
        try:
            plan = auto_update.stable_plan(manifest, staged.plat, self.running)
        except app_update.UpdateRefused:
            plan = None
        if not auto_update.still_published(state, plan):
            auto_update.discard_staged(self.places.stage, state)
            _note(state, now, staged.version, "verify", "withdrawn", WITHDRAWN)
            return "withdrawn"
        auto_update.confirm_staged(state, now)
        return ""

    def _not_today(self, state: dict, version: str, today: str) -> None:
        if auto_update.note_download_failure(state, version, today):
            auto_update.set_notice(
                state,
                "download",
                version,
                f"SlowBooks Pro could not get version {version} ready to install "
                f"on {auto_update.DOWNLOAD_NIGHTS} days, and has stopped trying. "
                "You can install it yourself from the download page. Turning "
                "Install updates automatically off and on again makes it try "
                "once more.",
                self.clock(),
            )

    def _hand_to_the_person(self, state, now, version, path, today) -> str:
        try:
            self.open_image(path)
        except Exception:
            logger.exception("The disk image could not be opened")
            _note(state, now, version, "open", "failed", "The disk image did not open.")
            self._not_today(state, version, today)
            return "open-failed"
        # once a day until the new version is the one running
        state["declined"] = f"{version} {today}"
        state["offered"] = {"version": version, "at": auto_update._iso(now)}
        _note(state, now, version, "open", "offered", "The disk image was opened.")
        if self.tell is not None:
            self.tell(mac_text(version))
        return "offered"

    def _install(self, state, now, version, path, mode, when) -> str:
        log = self.places.stage / INSTALL_LOG
        arguments = installer_arguments(mode, log, relaunch=(when == "start"))
        # on disk before the installer starts: it ends this process itself.
        # Timed from here, not from before the question and the copies.
        state["pending"] = {
            "to_version": version,
            "from_version": self.running,
            "started_at": auto_update._iso(self.clock()),
            "when": when,
        }
        _note(state, now, version, "install", "started", f"at {when}, {mode}")
        auto_update.save_state(self.places.state, state)
        try:
            process = self.start_installer(path, arguments)
        except Exception:
            logger.exception("The installer could not be started")
            state["pending"] = {}
            _note(state, now, version, "install", "failed", "It could not be started.")
            self._not_today(state, version, _day(now))
            return "start-failed"
        try:
            code = process.wait(timeout=self.wait_seconds)
        except Exception:
            # still running after the wait: the server says how it ended
            return "installing"
        if code != 0:
            # the installer ended without installing and this app is still
            # here (a declined permission prompt ends it this way)
            state["pending"]["exit_code"] = int(code)
            return "not-installed"
        return "installing"


# ---------------------------------------------------------------------------
# The server inside the app: how it ended, and the background download
# ---------------------------------------------------------------------------


def flush_audit(install: auto_update_host.Install, audit=None) -> int:
    """The Audit Log lines for what the launcher did with no server running."""
    from app.services import auto_update_admin

    audit = audit or auto_update_admin.audit_attempt
    written = 0
    with auto_update_admin.STATE_LOCK:
        try:
            state = auto_update.load_state(install.places.state)
        except auto_update.StateBusy:
            return 0  # owed still; written at the next start
        owed = [a for a in state.get("attempts", []) if a.get("audited") is False]
        for entry in owed:
            try:
                audit(
                    entry,
                    entry.get("from_version")
                    or (state.get("pending") or {}).get("from_version")
                    or __version__,
                )
            except Exception:
                logger.exception("Could not write the update's audit line")
                continue
            entry["audited"] = True
            written += 1
        if owed:
            auto_update.save_state(install.places.state, state)
    return written


def resolve(
    install: auto_update_host.Install,
    now: datetime,
    *,
    running: str = __version__,
    audit=None,
) -> str:
    """How the install the launcher started ended, said by the server at
    its start: the new version is running, or it is not. An install started
    under SETTLE ago that has not reported an exit is left alone ("waiting").
    A disk image the person was handed (macOS) is "installed" once the new
    version runs, and nothing at all until then."""
    from app.services import auto_update_admin, auto_update_server

    with auto_update_admin.STATE_LOCK:
        try:
            state = auto_update.load_state(install.places.state)
        except auto_update.StateBusy:
            return "state-busy"
        pending = state.get("pending") or {}
        offered = state.get("offered") or {}
        if not pending and offered:
            version = str(offered.get("version") or "")
            if app_update.is_version(version) and not auto_update.takes(
                version, running
            ):
                state["offered"] = {}
                state["declined"] = ""
                entry = auto_update.record_attempt(
                    state, now, version, "install", "installed", "by hand"
                )
                auto_update.discard_staged(install.places.stage, state)
                auto_update.save_state(install.places.state, state)
                try:
                    (audit or auto_update_admin.audit_attempt)(entry, running)
                except Exception:
                    logger.exception("Could not write the update's audit line")
                return "installed"
            return "nothing"
        if (
            pending
            and running != pending.get("to_version")
            and not auto_update.overtaken(
                running,
                str(pending.get("to_version") or ""),
                str(pending.get("from_version") or ""),
            )
        ):
            started = auto_update._when(pending.get("started_at"))
            if "exit_code" not in pending and started is not None:
                if started > now + auto_update._CLOCK_SLACK:
                    # the clock was set back since: SETTLE counts from now
                    state["pending"]["started_at"] = auto_update._iso(now)
                    auto_update.save_state(install.places.state, state)
                    return "waiting"
                if now - started < SETTLE:
                    return "waiting"
            if "exit_code" in pending and not state.get("apply_result"):
                state["apply_result"] = {
                    "result": "failed",
                    "detail": "The installer ended without installing "
                    f"(exit code {pending['exit_code']}).",
                }
                auto_update.save_state(install.places.state, state)
    return auto_update_server.resolve(install, now, running=running, audit=audit)


class Stager:
    """The background download: ``tick`` now and then while the app is open."""

    def __init__(
        self,
        install: auto_update_host.Install,
        *,
        clock: Callable[[], datetime],
        plat: str,
        fetch: Callable[[], dict] | None = None,
        fetch_file: Callable | None = None,
        check: Callable | None = None,
        audit=None,
        running: str = __version__,
    ):
        self.install = install
        self.places = install.places
        self.clock = clock
        self.plat = plat
        self.fetch = fetch or app_update.fetch_manifest
        self.fetch_file = fetch_file
        self.check = check
        self.audit = audit
        self.running = running

    def _tick(self) -> str:
        from app.services import auto_update_admin

        # The lock is held to read the record and to write it, never while
        # the list is asked for or the installer is downloaded and
        # checked: the Settings page reads the same record.
        with auto_update_admin.STATE_LOCK:
            try:
                base = auto_update.load_state(self.places.state)
            except auto_update.StateBusy:
                return "state-busy"
        if base.get("pending"):
            return "pending"
        state = copy.deepcopy(base)
        entries: list = []
        word = self._work(state, entries)
        return self._record(base, state, entries, word)

    def tick(self) -> str:
        settings = auto_update.load_settings(self.places.settings)
        if not settings["enabled"]:
            return "off"
        # One copy of the app at a time works on the download, and none
        # while a copy is at its install step (auto_update_lock).
        work = auto_update_lock.FileLock(self.places.home / auto_update_lock.WORK)
        if not work.take(exclusive=True):
            work.release()
            return "another-copy"
        try:
            return self._tick()
        finally:
            work.release()

    def _record(self, base: dict, state: dict, entries: list, word: str) -> str:
        """Put what the work changed onto the record as it is on disk now,
        then say it in the Audit Log. "changed" when someone else changed
        the same part of the record meanwhile: nothing is written or said,
        and the next look starts from the record as it is."""
        from app.services import auto_update_admin

        if state == base:
            return word
        with auto_update_admin.STATE_LOCK:
            try:
                current = auto_update.load_state(self.places.state)
            except auto_update.StateBusy:
                return "state-busy"
            merged = auto_update.changes_recorded(base, state, current)
            if merged is None:
                logger.warning("The update's record changed during the download")
                return "changed"
            auto_update.save_state(self.places.state, merged)
        audit = self.audit or auto_update_admin.audit_attempt
        for entry in entries:
            try:
                audit(entry, self.running)
            except Exception:
                logger.exception("Could not write the update's audit line")
        return word

    def _work(self, state: dict, entries: list) -> str:
        """The look at the list and, when it is time, the download: on the
        caller's own copy of the record, with no lock held."""
        try:
            manifest = self.fetch()
        except app_update.UpdateRefused:
            return "no-manifest"
        try:
            plan = auto_update.stable_plan(manifest, self.plat, self.running)
        except app_update.UpdateRefused:
            plan = None
        now = self.clock()
        # a staged file is kept only while the list names its version and
        # its file; the launcher installs nothing else
        kept = (state.get("staged") or {}).get("version")
        if kept and not auto_update.still_published(state, plan):
            auto_update.discard_staged(self.places.stage, state)
            entries.append(
                auto_update.record_attempt(
                    state, now, kept, "download", "withdrawn", WITHDRAWN
                )
            )
        elif kept:
            auto_update.confirm_staged(state, now)
        if plan is None:
            return "current"
        step = auto_update.next_step(state, plan.version, now)
        if step != "download":
            return step
        today = _day(now)
        if today in (state.get("download") or {}).get("nights", []):
            return "tried-today"
        try:
            auto_update.stage_installer(
                plan,
                self.places.stage,
                state,
                now,
                fetch_file=self.fetch_file,
                check=self.check,
            )
        except Exception as exc:
            # a refusal, or anything nobody planned for (a system tool
            # that never answered): a failed try either way
            if not isinstance(exc, (app_update.UpdateRefused, OSError)):
                logger.exception("Staging the update failed")
            detail = getattr(exc, "sentence", "") or "It was not kept."
            entries.append(
                auto_update.record_attempt(
                    state, now, plan.version, "download", "failed", detail
                )
            )
            if auto_update.note_download_failure(state, plan.version, today):
                auto_update.set_notice(
                    state,
                    "download",
                    plan.version,
                    f"SlowBooks Pro could not download version {plan.version} "
                    f"on {auto_update.DOWNLOAD_NIGHTS} days, and has stopped "
                    "trying. You can install it yourself from the download "
                    "page. Turning Install updates automatically off and on "
                    "again makes it try once more.",
                    now,
                )
            return "download-failed"
        auto_update.clear_download_failures(state)
        state["declined"] = ""
        entries.append(
            auto_update.record_attempt(
                state, now, plan.version, "download", "staged", plan.sha256
            )
        )
        return "staged"


_thread: threading.Thread | None = None
_stop = threading.Event()


def start() -> bool:
    """In the server inside the desktop app: say how the last install ended,
    then keep the next one downloaded. True when the thread was started."""
    global _thread
    install = auto_update_host.this_install()
    if install.kind != "desktop" or not install.offered or _thread is not None:
        return False
    import sys

    plat = "macos" if sys.platform == "darwin" else "windows"
    stager = Stager(install, clock=lambda: datetime.now(timezone.utc), plat=plat)

    def report() -> bool:
        """How the last install ended; False when the record was in use
        just now, and it is to be read at the next turn."""
        try:
            word = resolve(install, datetime.now(timezone.utc))
            flush_audit(install)
        except Exception:
            logger.exception("Could not read how the last update ended")
            return True
        return word != "state-busy"

    def loop():
        reported = report()
        wait = FIRST_CHECK_SECONDS
        last = ""
        while not _stop.wait(wait):
            wait = CHECK_EVERY_SECONDS
            if not reported:
                reported = report()
            try:
                word = stager.tick()
            except Exception:
                logger.exception("The automatic update's check failed")
                word = "error"
            if word != last:
                logger.info("automatic update: %s", word)
                last = word

    _thread = threading.Thread(target=loop, name="slowbooks-auto-update", daemon=True)
    _thread.start()
    return True
