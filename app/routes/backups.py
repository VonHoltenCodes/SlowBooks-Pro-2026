# ============================================================================
# Backup/Restore Routes — accessible from settings page
# Feature 11: Create, list, download, restore backups
# ============================================================================


import logging
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from app.services.terminology import said
from app.schemas.common import StrictModel
from typing import Optional

from app.database import get_db
from app.routes._roles import may_download_backups
from app.services import backup_service
from app.services.backup_service import (
    PRE_RESTORE_TAG,
    create_backup,
    restore_backup,
)

router = APIRouter(prefix="/api/backups", tags=["backups"])
logger = logging.getLogger(__name__)


class BackupCreate(StrictModel):
    notes: Optional[str] = None


class RestoreRequest(StrictModel):
    filename: str
    # A backup that belongs to another company is refused (409, code
    # "other_company") unless the person has confirmed it a second time.
    allow_other_company: bool = False
    # A backup encrypted under another key (409, code "other_key") is
    # opened with the recovery key it was made under (#290).
    recovery_key: Optional[str] = None


# ---------------------------------------------------------------------------
# A backup when the company closes (#1538): Settings -> Backups
# ---------------------------------------------------------------------------


class AtCloseUpdate(StrictModel):
    enabled: bool
    # a whole number from 1 to 30; checked by the service, which says so
    keep: Optional[int | str] = None


def _signed_in_admin(request: Request) -> bool:
    """An administrator signed in to SlowBooks Pro: never an API token, the
    AI assistant's included, whatever it was allowed (the setting is not
    one of the things a token's "Can make backups" reaches)."""
    from app.routes._roles import is_admin

    if getattr(getattr(request, "state", None), "token_principal", None):
        return False
    return is_admin(request)


def _require_signed_in_admin(request: Request) -> None:
    if not _signed_in_admin(request):
        raise HTTPException(
            status_code=403,
            detail="Only an administrator signed in to SlowBooks Pro can change this.",
        )


@router.get("/at-close")
def at_close_setting(request: Request, db: Session = Depends(get_db)):
    """Whether a backup is made when the company closes, how many are kept,
    whether it can be turned on here (and why not), and, for an
    administrator, the notice of the last one that was not made."""
    from app.services import close_backup

    return close_backup.describe(db, admin=_signed_in_admin(request))


@router.put("/at-close")
def save_at_close_setting(
    data: AtCloseUpdate, request: Request, db: Session = Depends(get_db)
):
    """An administrator turns the backup at close on or off and sets how
    many to keep (1 to 30). Refused, with the reason, where it cannot work:
    a PostgreSQL server without pg_dump."""
    from app.services import close_backup

    _require_signed_in_admin(request)
    try:
        close_backup.save(db, data.enabled, data.keep)
    except close_backup.SettingRefused as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc))
    return close_backup.describe(db, admin=True)


@router.post("/at-close/dismiss")
def dismiss_at_close_notice(request: Request, db: Session = Depends(get_db)):
    """The administrator has read the notice: it is not shown again."""
    from app.services import close_backup

    _require_signed_in_admin(request)
    close_backup.dismiss(db)
    return close_backup.describe(db, admin=True)


@router.get("")
def list_backups(db: Session = Depends(get_db)):
    """This company's backups whose files still exist on disk. The folder is
    shared by every company on the machine; another company's backups are
    not listed (explore 2.17.3, macbase1 F25)."""
    return backup_service.list_company_backups(db)


@router.post("")
def make_backup(data: BackupCreate = BackupCreate(), db: Session = Depends(get_db)):
    result = create_backup(db, notes=data.notes)
    if not result.get("success"):
        raise HTTPException(
            status_code=500, detail=result.get("error", "Backup failed")
        )
    return result


def _company_backup_path(db: Session, filename: str):
    """A path for one of THIS company's listed backups, else a 404. The
    listing is the system of record for what may be served;
    backup_path() (basename + allow-list + normpath containment) is the
    sanitizer static analyzers recognise (CodeQL py/path-injection)."""
    filepath = backup_service.backup_path(filename)
    if filepath is None:
        raise HTTPException(status_code=400, detail="Invalid filename")
    listed = {b["filename"] for b in backup_service.list_company_backups(db)}
    if filepath.name not in listed or not filepath.exists():
        raise HTTPException(status_code=404, detail="Backup file not found")
    return filepath


@router.get("/download/{filename}")
def download_backup(filename: str, request: Request, db: Session = Depends(get_db)):
    # A backup is the whole company: every record, the sign-ins' password
    # hashes, the encrypted keys, and the payroll and HR records only an
    # administrator may read. Any role could download it (2.18.0 gate: a
    # read-only sign-in took the whole database). An API token an
    # administrator let make backups may take its copy too (#434).
    if not may_download_backups(request):
        raise HTTPException(status_code=403, detail="Admin role required")
    filepath = _company_backup_path(db, filename)
    # The whole company left the server: the audit log says who took it
    # ("token:<label>" for a program, #434).
    from app.services.audit import log_event

    log_event(
        db,
        table_name="backups",
        record_id=0,
        action="EXPORT",
        new_values={"filename": filepath.name},
    )
    db.commit()
    return FileResponse(
        str(filepath), filename=filepath.name, media_type="application/octet-stream"
    )


@router.delete("/{filename}")
def delete_backup(filename: str, request: Request, db: Session = Depends(get_db)):
    """Delete one of this company's backups, file and record.

    An administrator signed in only: an API token never deletes a backup,
    whatever permission it carries (the same boundary as restore). Another
    company's file is not in this company's listing and so is not found."""
    _require_signed_in_admin(request)
    result = backup_service.delete_backup(db, filename)
    if not result.get("success"):
        raise HTTPException(
            status_code=result.get("status", 500),
            detail=result.get("error", "Could not delete backup"),
        )
    return {
        "success": True,
        "status": "deleted",
        "filename": result["filename"],
        "message": f"Backup {result['filename']} deleted",
    }


@router.post("/restore")
def restore(data: RestoreRequest, request: Request, db: Session = Depends(get_db)):
    """Replace this company's books with a backup.

    Refused, with nothing changed: a name that is not a backup file (400),
    a file that is not there (404), another company's backup unless
    confirmed again (409 "other_company" — every company's backups share
    one folder, and this used to copy any of them over the open company),
    a copy made by a newer version this one cannot open (409
    "newer_version"), and books from before 2.29.0, which this version does
    not migrate (409 "before_floor", #769). Otherwise a safety backup of the books as they are is
    taken first, and named in the answer, so a restore can be undone."""
    filepath = backup_service.backup_path(data.filename)
    if filepath is None:
        raise HTTPException(status_code=400, detail="Invalid filename")
    if not filepath.exists():
        raise HTTPException(
            status_code=404, detail=said("Backup file not found: {}", filepath.name)
        )

    # #1312: a file that is not a company file is not copied over the books.
    # Every check a chosen file gets, before anything else reads it; an
    # encrypted backup no key in hand opens is checked once its recovery
    # key is given.
    refused = backup_service.backup_file_problem(filepath.name, data.recovery_key)
    if refused:
        raise HTTPException(
            status_code=refused["status"],
            detail={"code": refused["code"], "message": refused["message"]},
        )
    # An encrypted backup made under another key names its company only
    # once its recovery key is given: then this asks.
    other = backup_service.other_company(db, filepath.name, data.recovery_key)
    if other and not data.allow_other_company:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "other_company",
                "message": (
                    f"This backup holds the books of {other['backup_company']}, "
                    f"not {other['current_company']}. Restoring it would replace "
                    f"{other['current_company']}'s books with it. (If you renamed "
                    "this company since the backup was made, it is yours.)"
                ),
                **other,
            },
        )
    newer = backup_service.backup_revision_problem(filepath.name, data.recovery_key)
    if newer:
        raise HTTPException(
            status_code=409, detail={"code": "newer_version", "message": newer}
        )
    # #769: books from before 2.29.0 are not migrated by this build
    too_old = backup_service.backup_floor_problem(filepath.name, data.recovery_key)
    if too_old:
        raise HTTPException(
            status_code=409, detail={"code": "before_floor", "message": too_old}
        )
    locked = backup_service.backup_key_problem(filepath.name, data.recovery_key)
    if locked:
        raise HTTPException(status_code=409, detail=locked)

    # Restore overwrites the entire database — leave a breadcrumb BEFORE the
    # operation. The audit_log itself may be replaced by the restore, so this
    # row records intent in the CURRENT (pre-restore) DB; pair it with the
    # backup-file's own contents for the full picture. Committed immediately
    # so it survives even if the restore process aborts mid-way — and so the
    # safety backup below carries it. Once the restore has finished, the
    # restored books get a RESTORE row of their own (below).
    from app.services.audit import log_event

    log_event(
        db,
        table_name="backups",
        record_id=0,
        action="RESTORE",
        new_values={"filename": filepath.name},
        source="admin",
    )
    db.commit()

    safety = create_backup(
        db,
        notes=f"Taken automatically just before restoring {filepath.name}",
        backup_type="pre-restore",
        tag=PRE_RESTORE_TAG,
    )
    if not safety.get("success"):
        raise HTTPException(
            status_code=500,
            detail=(
                "Nothing was restored: a safety backup of the books as they are "
                "could not be made first. " + str(safety.get("error") or "")
            ).strip(),
        )

    # A restore signs everyone out, the administrator running it too: the
    # restored users table is not the one any live session was checked
    # against. Until the restored books carry their new restore mark, this
    # company's signed-in requests are asked to wait, in every worker.
    from app.services import auth as auth_service

    company_id = auth_service._company_id()
    mark = auth_service.new_restore_mark()
    try:
        with auth_service.restoring_company(mark, company_id):
            # The backups' records as they are now, the safety backup's
            # included: the restored books lack those made after the backup
            # (NEW-287). Read once this company's requests wait, so a backup
            # asked for from now on is made after the restore, not lost by it.
            records = backup_service.backup_records()
            result = _replace_books(
                db, filepath.name, data.recovery_key, safety, company_id, records
            )
            try:
                auth_service.end_sign_ins_after_restore(company_id, mark)
            except Exception:
                logger.exception("Could not end the sign-ins after a restore")
                _put_back(db, safety["filename"], company_id, records)
                raise HTTPException(
                    status_code=500,
                    detail=(
                        "The restore could not be finished. Your books are as "
                        "they were before the restore (safety backup "
                        f"{safety['filename']})."
                    ),
                )
            # before requests go on, so the first list shows them; never
            # fails the restore
            backup_service.put_back_backup_records(records, _actor(db))
            # The restore is done: the restored books' own log says so (the
            # row written above went into the books it replaced, and lives
            # on in the safety backup). Never fails the restore.
            backup_service.record_restore_in_restored_books(
                filepath.name, _actor(db), safety["filename"]
            )
    except auth_service.RestoreNotStarted:
        raise HTTPException(
            status_code=500,
            detail="The restore could not be started. Nothing was changed.",
        )
    # The restoring administrator is signed out here, so the page's reload
    # lands on the sign-in screen.
    _sign_out_here(request)
    # The start-up's pass over closed periods, for the restored file, so it
    # reads right on the cash basis without a restart (#1843). It never fails
    # the restore.
    from app.services import realign
    from app.services.cash_filing import catch_up_after_restore

    # a backup an older version made: its stored figures, as at an upgrade
    realign.after_restore(db)
    catch_up_after_restore(db)
    # The books now carry the backup's company name. The company list (the
    # picker) kept the name from before the restore, so a backup made before
    # a rename left the two disagreeing until the next start (2.18.0 gate,
    # skytech N4). Same rule as a rename in Settings: the books' name wins.
    restored_name = backup_service.read_backup_facts(
        filepath.name, data.recovery_key
    ).get("company_name")
    if restored_name:
        from app.services.company_service import sync_manifest_name

        try:
            sync_manifest_name(restored_name)
        except OSError:
            # the books are restored; the list catches up at the next start
            logger.exception("Could not rename the company list entry")
    return {**result, "safety_backup": safety["filename"]}


# How much of a file sent to restore from is held before it is written.
_UPLOAD_WRITE_BYTES = 4 * 1024 * 1024


@router.post("/restore/upload")
async def upload_for_restore(request: Request, filename: str = ""):
    """Restore from a file (#1312): a backup file chosen on this computer,
    sent as the request body, is checked and brought into the backups
    folder under a name the list shows for this company. The restore itself
    is the one above, asked for with the name this answers.

    An administrator's, never an API token's: the middleware refuses every
    token under /api/backups/restore. Refused, with nothing kept: a body
    over the size cap (413), a file that is not a SlowBooks Pro company
    backup (400), a backup from a newer version or from before the oldest
    this version migrates (409). A file that could be a backup encrypted
    under another key cannot be read without its recovery key: it is kept
    with "checked": false in the answer, and the restore asks for that key
    and checks the file then."""
    from app.routes._roles import require_admin
    from app.services import backup_files

    if getattr(request.state, "token_principal", None):
        raise HTTPException(
            status_code=403, detail="API tokens cannot restore a backup"
        )
    require_admin(request)
    if not backup_service._is_sqlite():
        raise HTTPException(
            status_code=400,
            detail=(
                "Restore from a file takes a SlowBooks Pro company file. This "
                "company runs on PostgreSQL: restore it with the database's "
                "own tools."
            ),
        )
    cap = backup_files.BACKUP_FILE_MAX_BYTES
    try:
        declared = int(request.headers.get("content-length") or 0)
    except ValueError:
        declared = 0
    if declared > cap:
        raise HTTPException(status_code=413, detail=backup_files.TOO_LARGE_MESSAGE)

    folder = backup_service.BACKUP_DIR
    folder.mkdir(parents=True, exist_ok=True)
    staged = backup_files.staging_path(folder)
    try:
        size = 0
        # readable by this account only from the first byte, as a backup is
        with backup_files._new_file(staged) as out:
            pending: list[bytes] = []
            held = 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > cap:
                    raise HTTPException(
                        status_code=413, detail=backup_files.TOO_LARGE_MESSAGE
                    )
                pending.append(chunk)
                held += len(chunk)
                if held >= _UPLOAD_WRITE_BYTES:
                    # disk writes off the event loop, a few MB at a time
                    await run_in_threadpool(out.write, b"".join(pending))
                    pending, held = [], 0
            if pending:
                await run_in_threadpool(out.write, b"".join(pending))
        # reading a file of up to 1 GB takes a while: off the event loop
        name, checked = await run_in_threadpool(_keep_upload, staged, filename)
    finally:
        staged.unlink(missing_ok=True)
    logger.info("a backup file was brought in to restore from as %s", name)
    return {"filename": name, "file_size": size, "checked": checked}


def _keep_upload(staged, filename: str) -> tuple[str, bool]:
    """Check a file sent to restore from and move it into the backups
    folder; (its name there, whether it was read). Raises the HTTP answer
    for a file that is refused."""
    from app.services import backup_files

    try:
        kind = backup_files.staged_kind(staged)
        key = None
        if kind == "encrypted":
            key = backup_service._key_in_hand(staged)
        checked = kind == "plain" or key is not None
        if checked:
            facts = backup_files.inspect(staged, key)
            problem = backup_files.version_problem(facts["revisions"])
            if problem is not None:
                raise problem
    except backup_files.BackupFileRefused as exc:
        status = 409 if exc.code in ("newer_version", "before_floor") else 400
        raise HTTPException(
            status_code=status, detail={"code": exc.code, "message": str(exc)}
        )
    folder = staged.parent
    for _attempt in range(20):
        name = backup_files.restore_name(
            filename, backup_service.company_slug(), folder
        )
        target = backup_service.backup_path(name)
        if target is None:
            break
        # never over a backup already there, one made a moment ago included
        if backup_files.claim(target):
            try:
                os.replace(staged, target)
            except OSError:
                target.unlink(missing_ok=True)  # the empty file it claimed
                raise
            return name, checked
    raise HTTPException(status_code=409, detail="Try again in a moment.")


def _sign_out_here(request: Request) -> None:
    """Clear this request's sign-in, keeping the company a server serving
    several shows its sign-in screen for."""
    from app.services.auth import end_sign_in_keeping_company

    end_sign_in_keeping_company(request.session)


def _actor(db: Session) -> str | None:
    """Who is running the restore, as the request's session names them."""
    info = getattr(db, "info", None)
    return info.get("acting_username") if isinstance(info, dict) else None


def _put_back(
    db: Session, safety_name: str, company_id: str | None, records=None
) -> None:
    """Put the books back from the safety copy after a restore that failed.
    The safety copy carries the restore mark the live sessions were signed in
    under, so they go on as before, and every backup's record but its own,
    which records (read before the restore) gives back. When the books
    cannot be put back, what is there now is not known, and every sign-in is
    ended; the books keep this company's id (company_id)."""
    back = restore_backup(db, safety_name)
    if back.get("success"):
        backup_service.bring_restored_books_up_to_date()
        backup_service.put_back_backup_records(records, _actor(db))
        return
    logger.error("Could not put the books back from %s", safety_name)
    from app.services import auth as auth_service

    try:
        auth_service.end_sign_ins_after_restore(company_id)
    except Exception:
        logger.exception("Could not end the sign-ins after a failed restore")


def _replace_books(
    db: Session,
    filename: str,
    recovery_key,
    safety: dict,
    company_id: str | None,
    records=None,
) -> dict:
    """Copy the backup over the books and bring them up to this version;
    on a failure put the books back and raise the HTTP answer."""
    result = restore_backup(db, filename, recovery_key)
    if not result.get("success"):
        # Map the service's error string to the right HTTP code so a missing
        # backup file is a 404 (operator can fix it) and a bad name is a 400,
        # rather than every failure looking like an unhelpful 500.
        err = result.get("error", "Restore failed")
        if "Invalid filename" in err:
            status_code = 400
        elif "not found" in err.lower():
            status_code = 404
        else:
            status_code = 500
            # A copy that failed part-way must not be left in place: put the
            # books back from the safety copy, and say where it is either way.
            _put_back(db, safety["filename"], company_id, records)
            err = (
                f"{err} Your books as they were are in the safety backup "
                f"{safety['filename']}."
            )
        raise HTTPException(status_code=status_code, detail=err)

    upgraded = backup_service.bring_restored_books_up_to_date()
    if not upgraded.get("success"):
        # Put the books back as they were rather than leave a file this
        # version cannot use.
        _put_back(db, safety["filename"], company_id, records)
        raise HTTPException(
            status_code=500,
            detail=(
                f"{upgraded.get('error')} Your books are as they were before the "
                f"restore (safety backup {safety['filename']})."
            ),
        )
    return result
