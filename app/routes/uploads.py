# ============================================================================
# File Uploads — the company logo, and the folder earlier versions shared
# Feature 15: Infrastructure D (UploadFile pattern)
#
# The logo is kept in the company's own database (app/services/file_store.py),
# not in the uploads folder every company on a desktop install shared: there
# it was one file, company_logo.<ext>, so one company's upload became every
# company's logo (2.18.0 gate, macbase1 NEW-14 and skytech). The app icons an
# administrator uploads are kept the same way.
#
# /legacy is that shared folder: an administrator sees what it still holds
# and removes it once every company has copied its files in
# (app/services/legacy_uploads.py).
# ============================================================================

import logging

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.services.terminology import said
from app.database import get_db
from app.routes._roles import require_admin
from app.services import file_store, legacy_uploads, upload_limits

router = APIRouter(prefix="/api/uploads", tags=["uploads"])
logger = logging.getLogger(__name__)

# Map of allowed content-type -> filename extension. Deriving the extension
# from the verified content-type instead of from the user-supplied filename
# means a renamed file is never stored or served under a misleading type.
#
# SVG note: SVG can contain inline <script>. The logo is only ever shown
# through <img> (which runs no script) or embedded in a PDF, and the route
# that serves it sends a sandboxing Content-Security-Policy, so opening its
# URL directly runs nothing either.
_LOGO_EXT_BY_TYPE = file_store.LOGO_TYPES

_LOGO_MAX_BYTES = 5 * 1024 * 1024  # 5 MB — generous for a logo, blocks abuse

# An uploaded app icon: the pixels its shorter side needs, the pixels it
# wants to look sharp, and the content type each image format is.
_ICON_MIN_PX = 192
_ICON_SOFT_PX = 512
# The multipart framing around the file in the request body.
_ICON_FORM_OVERHEAD = 64 * 1024
_ICON_BY_FORMAT = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "WEBP": "image/webp",
    "GIF": "image/gif",
}


DAMAGED_IMAGE = (
    "The image file is cut short or damaged; export it again and upload that."
)


def _refuse_damaged_image(content: bytes) -> None:
    """A raster logo is decoded whole before it is kept (2.31.5 gate
    NEW-201): a PNG cut short passed the type, empty and size checks, and
    every PDF that carries the logo then failed in WeasyPrint ("Truncated
    File Read"). SVG is not decoded here.

    verify() reads a PNG through to its end chunk and checks every chunk;
    it is what catches the cut-short PNG, since WeasyPrint turns on Pillow's
    LOAD_TRUNCATED_IMAGES for the whole process and load() alone then
    passes it. load() then decodes the pixels.

    Only the logo's own formats are opened, and an image with more pixels
    than upload_limits.MAX_IMAGE_PIXELS is refused before it is decoded."""
    formats = upload_limits.LOGO_IMAGE_FORMATS
    try:
        with upload_limits.open_image(content, formats) as img:
            img.verify()
        with upload_limits.open_image(content, formats) as img:
            img.load()
    except upload_limits.ImageTooLarge as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        raise HTTPException(status_code=400, detail=DAMAGED_IMAGE)


@router.post("/logo")
async def upload_logo(
    request: Request, file: UploadFile = File(...), db: Session = Depends(get_db)
):
    # the logo is a company setting, and settings are the administrator's
    require_admin(request)
    content_type = (file.content_type or "").lower()
    if content_type not in _LOGO_EXT_BY_TYPE:
        raise HTTPException(
            status_code=400,
            detail=said(
                "Logo must be a PNG, JPEG, GIF, WebP, or SVG image (got '{}').",
                file.content_type or "unknown",
            ),
        )

    # read to the limit and no further: a larger file is not held in memory
    try:
        content = await upload_limits.read_limited(file, _LOGO_MAX_BYTES)
    except HTTPException:
        size = file.size or _LOGO_MAX_BYTES + 1
        raise HTTPException(
            status_code=400,
            detail=f"Logo is too large ({size // 1024} KB). "
            f"Maximum {_LOGO_MAX_BYTES // (1024 * 1024)} MB.",
        )
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    if content_type != "image/svg+xml":
        _refuse_damaged_image(content)

    row = file_store.replace_logo(db, content, content_type)
    db.commit()
    return {"path": file_store.logo_url(row), "message": "Logo uploaded successfully"}


@router.get("/logo")
def logo_info(db: Session = Depends(get_db)):
    """The current logo's address and where it came from: Settings says so
    when the upgrade copied it in from the folder every company shared."""
    return file_store.logo_info(file_store.current_logo(db))


@router.delete("/logo")
def remove_logo(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    file_store.remove_logo(db)
    # "Show the company logo in SlowBooks Pro" goes off with the logo it
    # showed (2.32.0): a logo uploaded later shows in the app only once an
    # administrator turns it on again, where Settings offers it.
    from app.services import app_icon, company_logo
    from app.services.settings_service import get_setting_raw, set_setting

    if (get_setting_raw(db, company_logo.SETTING) or "").strip() == "true":
        set_setting(db, company_logo.SETTING, "false")
    # The app icon goes back to the turtle when it was the logo: the logo
    # is gone, so there is nothing left to draw the icon from (2.33.0).
    if (get_setting_raw(db, app_icon.SETTING) or "").strip() == app_icon.COMPANY_LOGO:
        set_setting(db, app_icon.SETTING, app_icon.DEFAULT_CHOICE)
    db.commit()
    return {"status": "deleted"}


@router.get("/logo/{file_id}")
def logo_image(file_id: int, db: Session = Depends(get_db)):
    """The logo image, from this company's own database."""
    return file_store.logo_response(db, file_store.logo_row(db, file_id))


def _store_app_icon(db: Session, content: bytes, filename: str) -> dict:
    """The blocking half of an icon upload (decoding the image, the shared
    lock, the add and the commit), run in a worker thread so the event loop
    keeps serving other requests while an image is decoded or the lock is
    waited for."""
    if len(file_store.app_icon_rows(db)) >= file_store.APP_ICON_LIMIT:
        raise HTTPException(
            status_code=400,
            detail=f"You can keep up to {file_store.APP_ICON_LIMIT} icons. "
            "Delete one to upload another.",
        )
    # the declared type said PNG but the bytes said something else: the
    # real type is what the image itself decodes to, and the pixels are
    # what the icon is held to
    import io

    from PIL import Image

    from app.services import app_icon

    try:
        with Image.open(io.BytesIO(content)) as img:
            fmt = img.format
            width, height = img.size
    except Exception:
        raise HTTPException(status_code=400, detail=DAMAGED_IMAGE)
    real_type = _ICON_BY_FORMAT.get(fmt)
    if real_type is None:
        raise HTTPException(
            status_code=400,
            detail="The file is not a PNG, JPG, WebP or GIF image.",
        )
    if width * height > app_icon.MAX_LOGO_PIXELS:
        raise HTTPException(
            status_code=400,
            detail="That image has too many pixels; resize it and upload it again.",
        )
    if min(width, height) < _ICON_MIN_PX:
        raise HTTPException(
            status_code=400,
            detail=f"That image is {width} x {height} px. An icon needs "
            f"at least {_ICON_MIN_PX} px on its shorter side.",
        )

    # decoded whole only now that its pixel count is known to be small
    _refuse_damaged_image(content)

    # the decoding above stays outside the lock; only the count, the add,
    # the recount and the commit are inside it. The in-process lock covers
    # threads; lock_app_icon_slots covers other worker processes.
    with file_store.APP_ICON_LOCK:
        file_store.lock_app_icon_slots(db)
        if len(file_store.app_icon_rows(db)) >= file_store.APP_ICON_LIMIT:
            raise HTTPException(
                status_code=400,
                detail=f"You can keep up to {file_store.APP_ICON_LIMIT} icons. "
                "Delete one to upload another.",
            )
        row = file_store.add_app_icon(db, content, real_type, filename)
        db.flush()
        if len(file_store.app_icon_rows(db)) > file_store.APP_ICON_LIMIT:
            # another worker slipped in between the count and the add
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"You can keep up to {file_store.APP_ICON_LIMIT} icons. "
                "Delete one to upload another.",
            )
        db.commit()
    return {
        **file_store.app_icon_info(row),
        "width": width,
        "height": height,
        "warning": (
            f"That image is under {_ICON_SOFT_PX} px on its shorter side, "
            f"so it will look soft on large icons. {_ICON_SOFT_PX} px or "
            "more looks best."
            if min(width, height) < _ICON_SOFT_PX
            else None
        ),
        "message": "Icon uploaded successfully",
    }


@router.post(
    "/app-icons",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {"file": {"type": "string", "format": "binary"}},
                    }
                }
            },
        }
    },
)
async def upload_app_icon(request: Request, db: Session = Depends(get_db)):
    # an uploaded icon is the administrator's choice, so the writes are hers
    require_admin(request)
    # the body size is refused before the body is read into memory
    declared = request.headers.get("content-length")
    if not (declared is not None and declared.isascii() and declared.isdigit()):
        raise HTTPException(
            status_code=411,
            detail="The upload did not say how large it is, so it was not accepted.",
        )
    # more than twelve digits is past any cap, and int() of a very long
    # digit string would raise ValueError
    if len(declared) > 12:
        raise HTTPException(
            status_code=400,
            detail=f"Icon is too large. "
            f"Maximum {file_store.APP_ICON_MAX_BYTES // (1024 * 1024)} MB.",
        )
    if int(declared) > file_store.APP_ICON_MAX_BYTES + _ICON_FORM_OVERHEAD:
        raise HTTPException(
            status_code=400,
            detail=f"Icon is too large. "
            f"Maximum {file_store.APP_ICON_MAX_BYTES // (1024 * 1024)} MB.",
        )
    form = await request.form()
    file = form.get("file")
    if file is None or not hasattr(file, "read"):
        raise HTTPException(status_code=400, detail="No file was sent.")
    content_type = (file.content_type or "").lower()
    if content_type in (
        "image/heic",
        "image/heif",
        "image/heic-sequence",
        "image/heif-sequence",
    ):
        raise HTTPException(
            status_code=400,
            detail="HEIC and HEIF photos cannot be used here; export the "
            "image as a PNG or JPG and upload that.",
        )
    if content_type not in file_store.APP_ICON_TYPES:
        raise HTTPException(
            status_code=400,
            detail=said(
                "The icon must be a PNG, JPG, WebP or GIF image (got '{}').",
                file.content_type or "unknown",
            ),
        )

    # a declared length is required above, so the body is never larger than
    # the cap plus the form's overhead; read at most one byte past the cap
    # anyway
    content = await file.read(file_store.APP_ICON_MAX_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(content) > file_store.APP_ICON_MAX_BYTES:
        raise HTTPException(
            status_code=400,
            detail=f"Icon is too large. "
            f"Maximum {file_store.APP_ICON_MAX_BYTES // (1024 * 1024)} MB.",
        )
    return await run_in_threadpool(
        _store_app_icon, db, content, (file.filename or "icon")[:255]
    )


@router.get("/app-icons")
def list_app_icons(request: Request, db: Session = Depends(get_db)):
    """For the administrator's picker: the icons uploaded, oldest
    first, with the limits an upload is held to."""
    require_admin(request)
    return {
        "icons": [file_store.app_icon_info(r) for r in file_store.app_icon_rows(db)],
        "limit": file_store.APP_ICON_LIMIT,
        "min_px": _ICON_MIN_PX,
        "soft_px": _ICON_SOFT_PX,
        "max_bytes": file_store.APP_ICON_MAX_BYTES,
    }


@router.get("/app-icons/{file_id}")
def app_icon_image(request: Request, file_id: int, db: Session = Depends(get_db)):
    """For the administrator's picker: one icon's bytes, from this company's
    own database."""
    require_admin(request)
    return file_store.app_icon_response(db, file_store.app_icon_row(db, file_id))


@router.delete("/app-icons/{file_id}")
def remove_app_icon(request: Request, file_id: int, db: Session = Depends(get_db)):
    """One icon is gone. When it was the chosen app icon the choice goes
    back to the turtle, so the app never points at a missing icon."""
    require_admin(request)
    if not file_store.delete_app_icon(db, file_id):
        raise HTTPException(status_code=404, detail="No such icon.")
    from app.services import app_icon
    from app.services.settings_service import get_setting_raw, set_setting

    if (get_setting_raw(db, app_icon.SETTING) or "").strip() == f"custom:{file_id}":
        set_setting(db, app_icon.SETTING, app_icon.DEFAULT_CHOICE)
    db.commit()
    return {
        "status": "deleted",
        "app_icon": get_setting_raw(db, app_icon.SETTING) or app_icon.DEFAULT_CHOICE,
    }


@router.get("/legacy")
def legacy_folder(request: Request, db: Session = Depends(get_db)):
    """What the folder releases before 2.18.0 kept every company's uploads
    in still holds, and which companies still have to copy their files
    from it: {"files", "bytes", "pending_companies", "pending_message",
    "can_remove"}."""
    require_admin(request)
    return legacy_uploads.folder_state(db)


@router.delete("/legacy")
def remove_legacy_folder(request: Request, db: Session = Depends(get_db)):
    """Delete the files in that folder, once no company still needs them.
    Each company keeps its own copies in its own database."""
    require_admin(request)
    try:
        result = legacy_uploads.remove_files(db)
    except legacy_uploads.StillNeeded as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if result["removed"]:
        # Who cleared it and when: the files were W-4s, I-9s and the rest.
        from app.services.audit import log_event

        try:
            log_event(
                db,
                table_name="shared_uploads",
                record_id=0,
                action="DELETE",
                new_values=result,
                source="admin",
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("Could not record the shared folder's removal")
    return result
