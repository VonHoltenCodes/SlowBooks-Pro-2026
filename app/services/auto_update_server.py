# ============================================================================
# Automatic updates (#1991): a Server Edition host updates itself overnight
#
# The running server never replaces itself. Inside its window, once the
# rules (auto_update) allow a version, it:
#
#   1. downloads and verifies the installer, and keeps it in the staging
#      folder (SYSTEM and Administrators alone can write there)
#   2. waits for a quiet server (quiet_meter)
#   3. verifies the staged file again, every check
#   4. makes a backup of every company it serves, and keeps them
#   5. checks once more that the server is still quiet
#   6. hands over: writes plan.json and the fixed apply script beside the
#      installer and starts a one-shot scheduled task, as SYSTEM, whose
#      command line is constant (auto_update_windows.task_xml). The script
#      (scripts/windows/auto-update-apply.ps1) checks the file a last time,
#      runs the installer, waits for the server to answer on the new
#      version, and writes how it ended.
#
# After the restart, ``resolve`` reads how it ended, writes the Audit Log
# line in every company and leaves the notice for the next administrator.
#
# ``Nightly`` holds no Windows code: the clock, the manifest, the download,
# the verifier, the meter, the backups and the hand-over are handed in, and
# the tests hand in stand-ins for all of them.
# ============================================================================

from __future__ import annotations

import copy
import json
import logging
import os
import re
import shutil
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from app import __version__
from app.services import app_update, auto_update, auto_update_admin, auto_update_host

logger = logging.getLogger(__name__)

PLAN_FILE = "plan.json"
APPLY_SCRIPT = "apply.ps1"
DONE_FILE = "apply-done.json"
PROGRESS_FILE = "apply-progress.json"
MIGRATED_FILE = "migrated.log"
SCRIPT_SOURCE = ("scripts", "windows", "auto-update-apply.ps1")

BACKUP_TYPE = "before-update"
BACKUP_TAG = "before-update"

# The manifest is asked for again this long after a failed read.
MANIFEST_RETRY_SECONDS = 30 * 60
TICK_SECONDS = 60

_IPV4 = re.compile(r"^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$")

DOWNLOAD_PAGE_WORDS = "You can install it yourself from the download page."


# ---------------------------------------------------------------------------
# Before installing: a backup of every company
# ---------------------------------------------------------------------------


def _copy_unopened(filename: str) -> dict:
    """A company this server lists but does not open (its file is encrypted
    under a key of its own, or is from another version): nothing has it
    open, so its file is copied as it lies, into the backups folder under a
    backup's name. A file that is not there has nothing to copy."""
    from app.services import backup_service, company_service

    path = company_service.company_db_path(filename)
    if path is None or not path.exists():
        return {"company": filename, "skipped": "its file is not there"}
    wal = path.with_name(path.name + "-wal")
    if wal.exists() and wal.stat().st_size > 0:
        return {"company": filename, "failed": "its file was not closed cleanly"}
    slug = re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-")[:60] or "company"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"{slug}_{stamp}-{BACKUP_TAG}.db"
    folder = backup_service.BACKUP_DIR
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / backup_service.staging_name(name)
    try:
        shutil.copyfile(path, partial)
        os.replace(partial, folder / name)
    except OSError:
        logger.exception("Could not copy %s before the update", filename)
        partial.unlink(missing_ok=True)
        return {"company": filename, "failed": "its file could not be copied"}
    return {"company": filename, "made": name}


def backup_every_company(version: str) -> list[dict]:
    """One backup of every company this server serves, made the way the
    backup at close is (backup_service.create_backup: the SQLite online
    backup, under the file's own key when it is encrypted; pg_dump on
    PostgreSQL), recorded in that company's books as "before-update". These
    are never removed by the app: only "at-close" backups are pruned.
    [{"company", "made" | "failed" | "skipped"}], never raises. It fails
    closed: a company list that cannot be read is a failed row and nothing
    is backed up, and the caller installs nothing."""
    from app import database
    from app.services import backup_service
    from app.services.served_companies import CompanyUnavailable

    notes = f"Made automatically before the update to version {version}"
    # the rows that failed before any backup: a list that cannot be read
    # (then there are no files), an entry that names no file
    files, results = auto_update_admin.files_to_back_up()
    for filename in files:
        shown = filename or ""
        try:
            with database.use_company(filename):
                db = database.SessionLocal()
                try:
                    db.info["audit_source"] = auto_update_admin.AUTOMATIC_USER
                    out = backup_service.create_backup(
                        db,
                        notes=notes,
                        backup_type=BACKUP_TYPE,
                        tag=BACKUP_TAG,
                        staged=True,
                    )
                finally:
                    db.close()
            if out.get("success"):
                results.append({"company": shown, "made": out["filename"]})
            else:
                logger.warning("backup before update: %s", out.get("error"))
                results.append({"company": shown, "failed": "the backup was not made"})
        except CompanyUnavailable:
            results.append(_copy_unopened(filename))
        except Exception:
            logger.exception("The backup before the update failed for %s", shown)
            results.append({"company": shown, "failed": "the backup was not made"})
    return results


# ---------------------------------------------------------------------------
# The hand-over
# ---------------------------------------------------------------------------


def health_address(environ=None) -> tuple[str, int]:
    """Where this server's own health check answers, from the address and
    port it was started on: loopback unless it was bound to one interface."""
    environ = os.environ if environ is None else environ
    host = (environ.get("APP_HOST") or "").strip()
    match = _IPV4.match(host)
    if not match or host == "0.0.0.0" or any(int(p) > 255 for p in match.groups()):
        host = "127.0.0.1"
    try:
        port = int(environ.get("APP_PORT") or "3001")
    except ValueError:
        port = 3001
    if not 1 <= port <= 65535:
        port = 3001
    return host, port


def apply_script_text() -> str:
    """The apply script as this build ships it (inside the program folder,
    which only an administrator can write to)."""
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return root.joinpath(*SCRIPT_SOURCE).read_text(encoding="ascii")


def write_handover(
    stage: Path,
    plan: app_update.Plan,
    *,
    from_version: str,
    host: str,
    port: int,
    script_text: str,
    now: datetime,
) -> None:
    """plan.json and apply.ps1, beside the staged installer. The plan holds
    five plain values, each of which the script checks against a strict
    pattern; the script is the build's own, written afresh each time, so
    what runs is never a file left from before."""
    for leftover in (DONE_FILE, PROGRESS_FILE, PLAN_FILE, APPLY_SCRIPT):
        try:
            (stage / leftover).unlink()
        except FileNotFoundError:
            pass
    auto_update._write_json(
        stage / PLAN_FILE,
        {
            "schema": auto_update.SCHEMA,
            "sha256": plan.sha256,
            "to_version": plan.version,
            "from_version": from_version,
            "health_host": host,
            "port": port,
            "created_at": auto_update._iso(now),
        },
    )
    with open(stage / APPLY_SCRIPT, "x", encoding="ascii", newline="\r\n") as fh:
        fh.write(script_text)


def hand_over(
    install: auto_update_host.Install,
    plan: app_update.Plan,
    *,
    win,
    now: datetime,
    from_version: str = __version__,
    environ=None,
    script_text: str | None = None,
) -> None:
    """Write the hand-over files and start the one-shot task. Raises
    (OSError when Windows refuses any part of it) with nothing stopped and
    nothing left to run later."""
    stage = install.places.stage
    host, port = health_address(environ)
    write_handover(
        stage,
        plan,
        from_version=from_version,
        host=host,
        port=port,
        script_text=apply_script_text() if script_text is None else script_text,
        now=now,
    )
    try:
        win.register_update_task(stage / APPLY_SCRIPT, stage)
        win.run_update_task()
    except Exception:
        # a task that was registered and not started must not run at the
        # next start of Windows, whatever went wrong
        try:
            win.delete_update_task()
        except Exception:
            logger.exception("The update task could not be removed")
        for name in (PLAN_FILE, APPLY_SCRIPT):
            try:
                (stage / name).unlink()
            except OSError:
                pass
        raise


# ---------------------------------------------------------------------------
# The new version, starting under the apply script: what it is about to migrate
# ---------------------------------------------------------------------------


def note_migration(stage: Path, db_path: Path, revisions, heads) -> bool:
    """Called by the launcher just before it brings a company file up to
    this version. While the apply script is at work (its progress file is
    there), a file that is not already at this version's revision is named
    in migrated.log BEFORE it is touched: the script puts the old program
    back only when that file is empty. A file whose revision cannot be read
    is named too. True when a line was written. Never raises."""
    try:
        if not (stage / PROGRESS_FILE).is_file():
            return False
        if revisions is not None and set(revisions) == set(heads):
            return False
        with open(stage / MIGRATED_FILE, "a", encoding="utf-8") as fh:
            fh.write(f"{__version__}\t{Path(db_path).name}\n")
            fh.flush()
            os.fsync(fh.fileno())
        return True
    except Exception:
        logger.exception("Could not note the migration for the update")
        return False


def note_migration_here(db_url: str, key: bytes | None = None) -> bool:
    """note_migration for this Windows computer's Server Edition folder."""
    if sys.platform != "win32" or not db_url.startswith("sqlite:///"):
        return False
    try:
        from app.services import auto_update_windows as win
        from app.services import migration_floor

        home = auto_update.home_for("server", "win32", program_data=win.program_data())
        stage = auto_update.Places(home).stage
        if not (stage / PROGRESS_FILE).is_file():
            return False
        db_path = Path(db_url[len("sqlite:///") :])
        try:
            revisions = migration_floor.file_revisions(db_path, key)
            heads = migration_floor.heads()
        except Exception:
            revisions, heads = None, ()
        return note_migration(stage, db_path, revisions, heads)
    except Exception:
        logger.exception("Could not note the migration for the update")
        return False


# ---------------------------------------------------------------------------
# After the restart: how it ended
# ---------------------------------------------------------------------------


def _failed_words(who: str, version: str, result: dict) -> str:
    detail = str(result.get("detail") or "").strip()
    words = f"{who} tried to update itself to version {version} and did not. "
    words += detail or "The update did not report how it ended."
    words += (
        f" It will not try version {version} again by itself. {DOWNLOAD_PAGE_WORDS}"
    )
    return words


def resolve(
    install: auto_update_host.Install,
    now: datetime,
    *,
    running: str = __version__,
    audit: Callable[[dict, str], int] | None = None,
) -> str:
    """Read how a handed-over install ended, once it has: the Audit Log line
    in every company, the notice for the next administrator, and, when it
    failed, the version marked so it is never tried again by itself.

    While the apply script is still at work (no apply-done.json yet, and
    not PENDING_LOST_AFTER since the hand-over) nothing is touched: the
    script writes its result into the same state file.

    "nothing", "waiting", "installed", "failed" or "overtaken" (a newer
    version was installed by hand meanwhile: nothing is marked failed and
    nobody is told); "state-busy" when the
    record could not be opened just now (nothing was changed)."""
    audit = audit or auto_update_admin.audit_attempt
    places = install.places
    with auto_update_admin.STATE_LOCK:
        try:
            state = auto_update.load_state(places.state)
        except auto_update.StateBusy:
            return "state-busy"  # in use just now (the script writes it)
        pending = state.get("pending") or {}
        result = state.get("apply_result") or {}
        if not result:
            # the script's own copy of its report, written after the state
            kept = auto_update._read_json(places.stage / DONE_FILE)
            if isinstance(kept, dict) and pending:
                result = kept
        if not pending and not result:
            return "nothing"
        # A server's apply script reports by itself when it is done. The
        # desktop app's installer has finished by the time the app runs again.
        server = install.kind == "server"
        who = "This server" if server else "SlowBooks Pro"
        done = (places.stage / DONE_FILE).is_file()
        if server and pending and not done:
            kept = pending.get("started_at")
            if not auto_update.pending_lost(state, now):
                if state["pending"].get("started_at") != kept:
                    # the clock was set back: the wait counts from now
                    auto_update.save_state(places.state, state)
                return "waiting"
        version = str(pending.get("to_version") or result.get("to_version") or "")
        from_version = str(
            pending.get("from_version") or result.get("from_version") or ""
        )
        if not app_update.is_version(version):
            # a record that names no version: nothing to say about it
            state["pending"] = {}
            state.pop("apply_result", None)
            auto_update.save_state(places.state, state)
            return "nothing"
        if running == version:
            outcome = "installed"
            came_from = f"from version {from_version} " if from_version else ""
            text = (
                f"{who} updated itself {came_from}to "
                f"version {version}. A backup of every company was made first."
            )
            entry = auto_update.record_attempt(
                state, now, version, "install", "installed", result.get("detail", "")
            )
            auto_update.set_notice(state, "installed", version, text, now)
            auto_update.discard_staged(places.stage, state)
        elif auto_update.overtaken(running, version, from_version):
            # a person installed a newer version by hand meanwhile: that
            # install did not fail, so nothing is marked and nobody is told
            outcome = "overtaken"
            entry = auto_update.record_attempt(
                state,
                now,
                version,
                "install",
                "overtaken",
                f"Version {running} is running: a newer version was installed "
                "by hand meanwhile.",
            )
            auto_update.discard_staged(places.stage, state)
        else:
            outcome = "failed"
            if not result:
                result = {
                    "detail": "The installer was started and did not finish; "
                    f"version {running} is still the one running."
                }
            auto_update.mark_failed(state, version, result.get("detail", ""), now)
            entry = auto_update.record_attempt(
                state, now, version, "install", "failed", result.get("detail", "")
            )
            auto_update.set_notice(
                state, "failed", version, _failed_words(who, version, result), now
            )
            auto_update.discard_staged(places.stage, state)
        if outcome != "overtaken":
            state["last_result"] = {
                "result": str(result.get("result") or outcome),
                "outcome": outcome,
                "to_version": version,
                "from_version": from_version,
                "running_version": running,
                "restored": result.get("restored") is True,
                "migrated": result.get("migrated") is True,
                "detail": str(result.get("detail") or "")[:500],
                "at": auto_update._iso(now),
            }
        state["pending"] = {}
        state.pop("apply_result", None)
        auto_update.save_state(places.state, state)
        try:
            (places.stage / DONE_FILE).unlink()
        except OSError:
            pass
    try:
        audit(entry, from_version)
    except Exception:
        logger.exception("Could not write the update's audit line")
    return outcome


# ---------------------------------------------------------------------------
# The night
# ---------------------------------------------------------------------------


class Nightly:
    """One server's overnight update. ``tick`` is called about once a minute
    and returns a word for what it did (the tests read it; the log gets it
    when it changes)."""

    def __init__(
        self,
        install: auto_update_host.Install,
        *,
        clock: Callable[[], datetime],
        local_clock: Callable[[], datetime],
        monotonic: Callable[[], float],
        meter,
        fetch: Callable[[], dict] | None = None,
        fetch_file: Callable | None = None,
        check: Callable | None = None,
        backups: Callable[[str], list] | None = None,
        handoff: Callable | None = None,
        make_private: Callable | None = None,
        audit: Callable[[dict, str], int] | None = None,
        running: str = __version__,
    ):
        self.install = install
        self.places = install.places
        self.clock = clock
        self.local_clock = local_clock
        self.monotonic = monotonic
        self.meter = meter
        self.fetch = fetch or app_update.fetch_manifest
        self.fetch_file = fetch_file
        self.check = check
        self.backups = backups or backup_every_company
        self.handoff = handoff
        self.make_private = make_private
        self.audit = audit or auto_update_admin.audit_attempt
        self.running = running
        self._manifest: dict | None = None
        self._manifest_night = ""
        self._manifest_failed_at: float | None = None
        self._base: dict = {}
        self._backed_up: tuple = ()
        # "Not tonight", kept here as well as in the record: a record that
        # could not be saved must not make the next tick try again.
        self._done_night = ""
        self._unsaved_night = ""

    # -- small parts --------------------------------------------------------

    def _quiet(self) -> bool:
        return auto_update.is_quiet(
            self.meter.in_flight(), self.meter.seconds_since_activity()
        )

    def _said(self, state: dict, version: str, step: str, result: str, detail=""):
        entry = auto_update.record_attempt(
            state, self.clock(), version, step, result, detail
        )
        try:
            self.audit(entry, self.running)
        except Exception:
            logger.exception("Could not write the update's audit line")

    def _folders(self) -> None:
        """The update folder and the staging folder in it are SYSTEM's and
        Administrators' alone, checked each time they are about to be used."""
        if self.make_private is not None:
            self.make_private(self.places.home)
            self.make_private(self.places.stage)

    def _manifest_for(self, night: str) -> dict | None:
        if self._manifest is not None and self._manifest_night == night:
            return self._manifest
        now = self.monotonic()
        if (
            self._manifest_failed_at is not None
            and now - self._manifest_failed_at < MANIFEST_RETRY_SECONDS
        ):
            return None
        try:
            self._manifest = self.fetch()
        except app_update.UpdateRefused:
            self._manifest = None
            self._manifest_failed_at = now
            return None
        self._manifest_night = night
        self._manifest_failed_at = None
        return self._manifest

    def _not_tonight(self, state: dict, version: str, night: str, what: str) -> None:
        """A step before the install failed: tried again on another night,
        DOWNLOAD_NIGHTS nights in all, then an administrator is told."""
        if auto_update.note_download_failure(state, version, night):
            auto_update.set_notice(
                state,
                "download",
                version,
                f"This server could not get version {version} ready to install on "
                f"{auto_update.DOWNLOAD_NIGHTS} nights ({what}), and has stopped "
                f"trying. {DOWNLOAD_PAGE_WORDS} Turning Update this server "
                "overnight off and on again makes it try once more.",
                self.clock(),
            )
        auto_update.note_night(state, night, busy=False)

    def _window_closed(self, state: dict) -> bool:
        """The window ended on a night the server was never quiet in. The
        night is read from the record, where it was written when it was
        first noted, so a restart in between does not lose it."""
        night, state["busy_night"] = str(state.get("busy_night") or ""), ""
        if not night or auto_update.night_done(state, night):
            return False
        if auto_update.note_night(state, night, busy=True):
            version = (state.get("staged") or {}).get("version", "")
            auto_update.set_notice(
                state,
                "busy",
                version,
                f"This server has version {version} ready to install, and has "
                f"not been quiet in its update hours for "
                f"{auto_update.BUSY_NIGHTS_NOTICE} nights in a row. Choose "
                "another hour under Settings, Users and security, Updates, or "
                "install it yourself from the download page.",
                self.clock(),
            )
            self._said(state, version, "wait", "busy", "never quiet in the window")
        return True

    # -- the tick -----------------------------------------------------------

    def tick(self) -> str:
        # how a handed-over install ended is read whatever the choice says now
        outcome = resolve(
            self.install, self.clock(), running=self.running, audit=self.audit
        )
        if outcome == "waiting":
            return "pending"
        if outcome == "state-busy":
            return outcome
        settings = auto_update.load_settings(self.places.settings)
        if not settings["enabled"]:
            return "off"
        # The lock is held to read the record and to write it, never
        # across the download, the checks or the backups: those take
        # minutes, and the Settings page reads the same record. The night
        # works on its own copy; _record puts what it changed onto the
        # record as it is on disk by then.
        with auto_update_admin.STATE_LOCK:
            try:
                self._base = auto_update.load_state(self.places.state)
            except auto_update.StateBusy:
                return "state-busy"  # in use just now: the next tick
        state = copy.deepcopy(self._base)
        try:
            return self._tick(state, settings)
        finally:
            if state.get("night"):
                self._done_night = state["night"]
            if self._record(state) == "unsaved":
                self._unsaved(state, settings)

    def _record(self, state: dict) -> str:
        """Write down what the night changed so far. "same" when it changed
        nothing (most ticks), "saved", "unsaved" when the file could not
        be read or written, "changed" when someone else changed the same
        part of the record meanwhile: then nothing is written and the
        night works from the record as it is at the next tick."""
        if json.dumps(state, sort_keys=True) == json.dumps(self._base, sort_keys=True):
            return "same"
        with auto_update_admin.STATE_LOCK:
            try:
                current = auto_update.load_state(self.places.state)
                merged = auto_update.changes_recorded(self._base, state, current)
                if merged is None:
                    logger.warning("The update's record changed while the night worked")
                    return "changed"
                auto_update.save_state(self.places.state, merged)
            except (auto_update.StateBusy, OSError):
                logger.exception("The update's record could not be saved")
                return "unsaved"
        self._base = copy.deepcopy(merged)
        state.clear()
        state.update(copy.deepcopy(merged))
        return "saved"

    def _unsaved(self, state: dict, settings: dict) -> None:
        """The record could not be written. What this tick did is not on
        disk, so the next tick would do it again (download again, every
        minute): the night is over for this server, in memory, and the
        Audit Log gets one line for it."""
        night = auto_update.window_night(self.local_clock(), settings["hour"])
        night = night or str(state.get("night") or "")
        if not night:
            return
        self._done_night = night
        if self._unsaved_night == night:
            return
        self._unsaved_night = night
        version = str((state.get("staged") or {}).get("version") or "")
        self._said(
            state,
            version,
            "record",
            "failed",
            "The update's record could not be saved; nothing more is tried tonight.",
        )

    def _tick(self, state: dict, settings: dict) -> str:
        night = auto_update.window_night(self.local_clock(), settings["hour"])
        if night is None:
            self._window_closed(state)
            return "outside"
        if state.get("busy_night") not in ("", night):
            # an earlier night's window ended with nobody here to see it
            # (the server was down, or was started inside this window)
            self._window_closed(state)
        if auto_update.night_done(state, night) or night == self._done_night:
            return "done"
        manifest = self._manifest_for(night)
        if manifest is None:
            return "no-manifest"
        try:
            plan = auto_update.stable_plan(manifest, "windows", self.running)
        except app_update.UpdateRefused:
            # nothing newer is published (or what is published is not for
            # this computer): that is tonight's answer
            auto_update.note_night(state, night, busy=False)
            return "current"
        now = self.clock()
        step = auto_update.next_step(state, plan.version, now)
        if step in ("failed-before", "gave-up", "wait"):
            auto_update.note_night(state, night, busy=False)
            return step
        if step == "download":
            try:
                self._folders()
                auto_update.stage_installer(
                    plan,
                    self.places.stage,
                    state,
                    now,
                    fetch_file=self.fetch_file,
                    check=self.check,
                    make_private=self.make_private,
                )
            except Exception as exc:
                # a refusal, a folder Windows will not make private, or
                # anything nobody planned for: a failed night either way
                if not isinstance(exc, (app_update.UpdateRefused, OSError)):
                    logger.exception("Staging the update failed")
                detail = getattr(exc, "sentence", "") or "The installer was not kept."
                self._said(state, plan.version, "download", "failed", detail)
                self._not_tonight(state, plan.version, night, "the download failed")
                return "download-failed"
            auto_update.clear_download_failures(state)
            self._said(state, plan.version, "download", "staged", plan.sha256)
            # on record before anything else is tried
            if self._record(state) == "changed":
                return "changed"
        # staged and allowed: wait for a quiet server
        if not self._quiet():
            state["busy_night"] = night
            return "busy"
        try:
            self._folders()
            auto_update.reverify_staged(
                self.places.stage,
                state,
                plan,
                check=self.check,
                running=self.running,
            )
        except Exception as refused:
            if isinstance(refused, OSError):
                auto_update.discard_staged(self.places.stage, state)
                detail = "The update folder is not SYSTEM's and Administrators' alone."
            elif isinstance(refused, app_update.UpdateRefused):
                detail = refused.sentence
            else:
                # anything nobody planned for is a failed night too; the
                # staged file is kept for the next one
                logger.exception("Checking the staged installer failed")
                detail = f"The check could not be made ({type(refused).__name__})."
            self._said(state, plan.version, "verify", "failed", detail)
            self._not_tonight(
                state, plan.version, night, "the staged installer failed its checks"
            )
            return "staged-refused"
        if self._backed_up != (night, plan.version):
            try:
                made = self.backups(plan.version)
            except Exception:
                logger.exception("The backups before the update failed")
                made = [{"company": "every company", "failed": "no backup was made"}]
            failed = [r for r in made if r.get("failed")]
            if failed:
                detail = "; ".join(
                    f"{r.get('company') or 'the company'}: {r['failed']}"
                    for r in failed
                )
                self._said(state, plan.version, "backup", "failed", detail)
                self._not_tonight(
                    state, plan.version, night, "a company could not be backed up"
                )
                return "backup-failed"
            names = ", ".join(r["made"] for r in made if r.get("made"))
            self._said(state, plan.version, "backup", "made", names)
            self._backed_up = (night, plan.version)
        # the backups took a while: someone may have signed in since
        if not self._quiet():
            state["busy_night"] = night
            return "busy"
        # The record that an install is under way is on disk before the
        # task is started: the task stops this server within seconds. It is
        # timed from here, not from before the download and the backups.
        handed = self.clock()
        state["pending"] = {
            "to_version": plan.version,
            "from_version": self.running,
            "started_at": auto_update._iso(handed),
            "night": night,
        }
        if not auto_update.load_settings(self.places.settings)["enabled"]:
            # turned off while the backups were made: nothing is installed
            state["pending"] = {}
            return "off"
        checked = copy.deepcopy(state.get("staged"))
        if self._record(state) != "saved" or state.get("staged") != checked:
            # no hand-over without its record on disk, or when the record
            # of the staged installer is no longer the one just checked
            state["pending"] = {}
            self._said(
                state,
                plan.version,
                "handover",
                "failed",
                "The record of the install could not be saved.",
            )
            self._not_tonight(
                state, plan.version, night, "the update's record could not be saved"
            )
            return "handover-failed"
        try:
            self.handoff(self.install, plan, now=handed, from_version=self.running)
        except Exception as exc:
            logger.exception("The update could not be handed over")
            state["pending"] = {}
            detail = str(exc) if isinstance(exc, OSError) else type(exc).__name__
            self._said(state, plan.version, "handover", "failed", detail[:300])
            self._not_tonight(
                state, plan.version, night, "the update task could not be started"
            )
            return "handover-failed"
        state["busy_night"] = ""
        auto_update.note_night(state, night, busy=False)
        self._said(state, plan.version, "install", "started", "handed to the task")
        return "handed-over"


# ---------------------------------------------------------------------------
# The thread
# ---------------------------------------------------------------------------

_thread: threading.Thread | None = None
_stop = threading.Event()


def start() -> bool:
    """Start the overnight thread on a Server Edition host that is offered
    automatic updates. It reads the choice at every tick, so turning it on
    needs no restart; while it is off a tick reads one small file and does
    nothing else. True when a thread was started."""
    global _thread
    install = auto_update_host.this_install()
    if install.mode != "overnight" or _thread is not None:
        return False
    import time

    from app.services import auto_update_windows as win
    from app.services import quiet_meter

    def handoff(install, plan, *, now, from_version):
        hand_over(install, plan, win=win, now=now, from_version=from_version)

    nightly = Nightly(
        install,
        clock=lambda: datetime.now(timezone.utc),
        local_clock=datetime.now,
        monotonic=time.monotonic,
        meter=quiet_meter,
        handoff=handoff,
        make_private=win.make_private_dir,
    )

    def loop():
        last = ""
        try:
            # after the restart: how the last update ended, at once
            resolve(install, datetime.now(timezone.utc))
        except Exception:
            logger.exception("Could not read how the last update ended")
        while not _stop.wait(TICK_SECONDS):
            try:
                word = nightly.tick()
            except Exception:
                logger.exception("The automatic update's tick failed")
                word = "error"
            if word != last:
                logger.info("automatic update: %s", word)
                last = word

    _thread = threading.Thread(target=loop, name="slowbooks-auto-update", daemon=True)
    _thread.start()
    return True


def read_plan(stage: Path) -> dict | None:
    """Tests and support: the plan as written."""
    try:
        return json.loads((stage / PLAN_FILE).read_text("utf-8"))
    except (OSError, ValueError):
        return None
