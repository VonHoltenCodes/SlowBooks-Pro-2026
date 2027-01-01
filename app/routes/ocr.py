# ============================================================================
# Receipt / Document Intake — OCR endpoints (Tier 2)
# See docs/design/receipt-intake.md + docs/design/receipt-intake-spec.md.
#
# POST /api/ocr/receipt          scan an image/PDF and extract fields
# GET  /api/ocr/status           is Tesseract available? (frontend gating)
# POST /api/ocr/intake/{id}/attach  link a stored scan to a saved document
# DELETE /api/ocr/intake/{id}    discard a pending scan
#
# A pending scan is kept in the company's own database (stored_files), not
# in an intake folder every company shared (2.18.0 gate).
# ============================================================================

import functools
import json
import logging
import re
from datetime import date as date_cls
from pathlib import Path

import anyio
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.services.terminology import said
from app.database import get_db
from app.models.bills import Bill
from app.models.invoices import Invoice
from app.models.transactions import Transaction
from app.schemas.attachments import AttachmentResponse
from app.schemas.ocr import (
    OcrAttachRequest,
    OcrField,
    OcrReceiptResponse,
    OcrRegionRequest,
    OcrRegionResponse,
    OcrStatusResponse,
    OcrWordBox,
)
from app.services import (
    file_store,
    ocr_engines,
    ocr_regions,
    ocr_service,
    ocr_template_store,
    receipt_queue,
)
from app.services.rate_limit import limiter
from app.services.settings_service import get_setting_raw
from app.services.upload_limits import (
    MAX_IMPORT_BYTES,
    SCAN_IMAGE_FORMATS,
    ImageTooLarge,
    open_image,
    read_limited,
)

logger = logging.getLogger(__name__)


def _identify(request: Request, db: Session = Depends(get_db)):
    db.info["scan_owner"] = receipt_queue.owner(request)


router = APIRouter(prefix="/api/ocr", tags=["ocr"], dependencies=[Depends(_identify)])

# Same MIME/extension philosophy as app/routes/attachments.py: reject anything
# a browser could render-and-execute; OCR input is images + PDFs only.
ALLOWED_CONTENT_TYPES = {"image/png", "image/jpeg", "image/webp", "application/pdf"}
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".pdf"}
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9 ._()\-]")


def _sanitize_filename(raw: str) -> str:
    """Mirror of attachments._sanitize_filename: strip path separators and
    restrict to a safe character set before the name is stored or sent."""
    base = Path(raw or "").name
    if not base or base.startswith("."):
        raise HTTPException(status_code=400, detail="Invalid filename")
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip()
    if not cleaned or cleaned.startswith(".") or "/" in cleaned or "\\" in cleaned:
        raise HTTPException(status_code=400, detail="Invalid filename")
    return cleaned


def _refuse_too_many_pixels(content: bytes) -> None:
    """An image with more pixels than the limit is refused before any
    engine decodes it (upload_limits.MAX_IMAGE_PIXELS; a phone photo is
    well under it). An image Pillow cannot open is left for the engine to
    read or refuse, as before."""
    try:
        open_image(content, SCAN_IMAGE_FORMATS).close()
    except ImageTooLarge as exc:
        raise HTTPException(status_code=413, detail=str(exc))
    except Exception:
        return


@router.get("/status", response_model=OcrStatusResponse)
def ocr_status(db: Session = Depends(get_db)):
    """Frontend gating + Settings-page status row (spec §6.6). Reports the
    active engine for this platform (engine seam, design doc §engines)."""
    info = ocr_engines.engine_status(get_setting_raw(db, "ocr_engine"))
    return OcrStatusResponse(
        available=info["available"],
        version=info["version"],
        languages=info["languages"] or None,
        engine=info["engine"],
        pdf=ocr_service.tesseract_info().get("pdf"),
    )


# Receipt scans run off the event loop in their own bounded worker allowance
# (separate from Starlette's 40-thread default pool) so PDF rasterization,
# Pillow preprocessing, OCR, and template replay keep uvicorn's event loop
# free for everyone else on Server Edition, and at most MAX_SCANS_AT_ONCE
# full-page scans run at a time in one process.
MAX_SCANS_AT_ONCE = receipt_queue.MAX_SCANS
_scans_at_once: anyio.CapacityLimiter | None = None


async def _scan_in_worker(fn, *args, **kwargs):
    """Run a receipt scan off the event loop, at most MAX_SCANS_AT_ONCE at a
    time, apart from the default thread pool the rest of the app uses."""
    global _scans_at_once
    if _scans_at_once is None:
        _scans_at_once = anyio.CapacityLimiter(MAX_SCANS_AT_ONCE)
    return await anyio.to_thread.run_sync(
        functools.partial(fn, *args, **kwargs), limiter=_scans_at_once
    )


def _scan_receipt_sync(
    db: Session, content: bytes, intake_id: str, content_type: str
) -> OcrReceiptResponse:
    """Synchronous receipt scan pipeline executed in a bounded worker thread."""
    engine = ocr_engines.get_engine(get_setting_raw(db, "ocr_engine"))
    db.commit()  # release the connection during recognition
    reason = engine.unavailable_reason()
    if reason:
        return OcrReceiptResponse(ocr_available=False, message=reason)

    # Rasterize PDFs (page 1, per spec §3; native on Windows/macOS, poppler
    # elsewhere — pdf_raster.py); images pass
    # through as-is — Tesseract decodes PNG/JPEG/WebP natively, so no image
    # library is involved on the Python side.
    multi_page = False
    try:
        if content_type == "application/pdf":
            ocr_input, page_count = ocr_service.rasterize_pdf(content)
            multi_page = page_count > 1
        else:
            ocr_input = content
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    try:
        # Runs on the bounded scan worker thread so Server Edition's event
        # loop stays free for other users. WinRT still hops to its own
        # persistent apartment thread inside WinRTEngine.recognize().
        result = engine.recognize(ocr_input)
    except ocr_engines.EngineUnavailable as exc:
        return OcrReceiptResponse(ocr_available=False, message=str(exc))
    except ocr_service.OCRRuntimeError as exc:
        # The engine ran and rejected the input — a corrupt or non-image
        # file with a valid MIME type is the user's to fix, not a 500.
        raise HTTPException(
            status_code=400,
            detail=f"Could not read the image — is it a valid receipt scan? ({exc})",
        )
    raw_text = result.text
    lang = result.language

    extracted = ocr_service.extract_receipt(raw_text)

    # Date default: receipts without a readable date use today (flagged).
    date_value = extracted["date"]
    date_is_default = False
    if not date_value:
        date_value = date_cls.today().isoformat()
        date_is_default = True

    partial_reasons = list(extracted["partial_reasons"])
    if date_is_default:
        partial_reasons.append("date not found — today's date used")

    # v3 template memory: if this merchant has a saved layout, region-OCR the
    # remembered boxes and prefer those reads (any engine — native engines
    # read prepared crops too). Fails closed to the v1 parse + canvas.
    template_fields: list[str] = []
    template_applied = False
    if result.words:
        word_dicts = [vars(w) for w in result.words]
        template = ocr_template_store.find_for_scan(
            db, extracted["merchant"]["value"], raw_text
        )
        if template is not None:
            reads = ocr_template_store.apply_template(
                db, template, ocr_input, word_dicts, engine=engine
            )
            template_fields = sorted(reads)
            for key in ("total", "subtotal", "tax"):
                if key in reads:
                    extracted[key] = reads[key]["value"]
                    if key == "total":
                        extracted["total_confidence"] = reads[key]["confidence"]
                    if key == "tax":
                        extracted["tax_detected"] = True
            if "date" in reads:
                date_value = reads["date"]["value"]
                date_is_default = False
                partial_reasons = [
                    r for r in partial_reasons if not r.startswith("date not found")
                ]
            if "reference" in reads:
                extracted["reference"] = reads["reference"]["value"]
            if "merchant" in reads:
                extracted["merchant"] = {
                    "value": reads["merchant"]["value"],
                    "confidence": reads["merchant"]["confidence"],
                }
            if ocr_template_store.reads_are_clean(reads):
                template_applied = True
                partial_reasons = []

    return OcrReceiptResponse(
        intake_id=intake_id,
        merchant=(
            OcrField(
                value=extracted["merchant"]["value"],
                confidence=extracted["merchant"]["confidence"],
            )
        ),
        date=date_value,
        date_is_default=date_is_default,
        total=extracted["total"],
        total_confidence=extracted["total_confidence"],
        subtotal=extracted["subtotal"],
        tax=extracted["tax"],
        tax_detected=extracted["tax_detected"],
        reference=extracted.get("reference"),
        language=lang,
        engine=result.engine,
        words=[OcrWordBox(**vars(w)) for w in result.words] or None,
        multi_page=multi_page,
        partial=bool(partial_reasons),
        partial_reasons=partial_reasons,
        raw_text=raw_text[:4000],
        template_applied=template_applied,
        template_fields=template_fields,
    )


@router.post("/receipt", response_model=OcrReceiptResponse)
@limiter.limit("30/minute")
async def scan_receipt(
    request: Request,
    background: BackgroundTasks,
    queued: bool = False,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Scan a receipt image/PDF, extract fields, store the scan for later
    attachment. Offloads the blocking scan pipeline to a bounded worker thread
    so concurrent requests on Server Edition stay responsive."""
    content = await read_limited(file, MAX_IMPORT_BYTES, "Receipt scan")

    content_type = (file.content_type or "").lower()
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=400,
            detail=said(
                "Receipt must be a PNG, JPEG, WebP image or PDF (got '{}').",
                file.content_type or "unknown",
            ),
        )
    extension = Path(file.filename or "").suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400, detail=said("File extension '{}' not allowed", extension)
        )

    if content_type != "application/pdf":
        await anyio.to_thread.run_sync(_refuse_too_many_pixels, content)
    try:
        intake_id = await anyio.to_thread.run_sync(
            functools.partial(
                ocr_service.save_intake,
                db,
                content,
                file.filename or "receipt",
                content_type,
                owner=db.info["scan_owner"],
            )
        )
    except ocr_service.IntakeFull:
        raise HTTPException(
            status_code=429, detail="Too many receipts waiting. Try again later."
        )
    if queued:
        return _enqueue(background, db, intake_id)
    # Existing API clients still get the extracted fields in one request.
    return await _run(intake_id, db)


async def _run(intake_id, db, *, wait=True):
    while True:
        for number in range(receipt_queue.MAX_SCANS):
            with receipt_queue.slot(number) as free:
                if free:
                    return await _scan_in_worker(
                        receipt_queue.read, db, intake_id, number, _scan_receipt_sync
                    )
        if not wait:
            return
        await anyio.sleep(0.25)


async def _background(bind, intake_id, wait):
    # Bind to the company that took the upload even if the window switches.
    with Session(bind, join_transaction_mode="create_savepoint") as db:
        try:
            await _run(intake_id, db, wait=wait)
        except HTTPException:
            pass  # read() has already recorded the failed attempt
        except Exception:
            logger.exception("Receipt scan failed")


def _enqueue(background, db, intake_id):
    background.add_task(_background, db.get_bind(), intake_id, True)
    return JSONResponse({"intake_id": intake_id, "state": "waiting"}, status_code=202)


def _receipt(db, intake_id):
    row = ocr_service.intake_file(db, intake_id)
    if row is None or row.scan_owner is None:
        raise HTTPException(
            status_code=404, detail="Scan not found or expired — scan the receipt again"
        )
    receipt_queue.recover(db, row)
    return row


@router.get("/intake")
def list_intakes(db: Session = Depends(get_db)):
    """Unexpired pending receipt scans visible to the signed-in user."""
    entries = ocr_service.list_intake(db)
    return {
        "count": len(entries),
        "items": [
            {
                "intake_id": e["intake_id"],
                "filename": e["original_filename"],
                "state": e["state"],
                "merchant": e["merchant"],
                "created_at": e["created_at"],
                "expires_in_hours": round(
                    ocr_service.INTAKE_TTL_HOURS - e["age_hours"], 1
                ),
            }
            for e in entries
        ],
        "ttl_hours": ocr_service.INTAKE_TTL_HOURS,
    }


@router.get("/intake/{intake_id}")
def scan_status(
    intake_id: str, background: BackgroundTasks, db: Session = Depends(get_db)
):
    row = _receipt(db, intake_id)
    state = row.scan_state
    if state == "waiting":
        db.commit()
        # A restart can leave a saved upload without its original task.
        background.add_task(_background, db.get_bind(), intake_id, False)
    return {
        "intake_id": intake_id,
        "state": state,
        "result": json.loads(row.scan_result) if state == "read" else None,
    }


@router.post("/intake/{intake_id}/retry")
@limiter.limit("30/minute")
def retry_scan(
    request: Request,
    intake_id: str,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    row = _receipt(db, intake_id)
    changed = (
        ocr_service.visible_intakes(db)
        .filter_by(id=row.id, scan_state="failed")
        .update({"scan_state": "waiting"})
    )
    db.commit()
    if not changed:
        raise HTTPException(status_code=409, detail="Scanning")
    return _enqueue(background, db, intake_id)


@router.post(
    "/intake/{intake_id}/attach", response_model=AttachmentResponse, status_code=201
)
def attach_intake(
    intake_id: str, body: OcrAttachRequest, db: Session = Depends(get_db)
):
    """Attach a stored scan to a saved document: the scan's stored file
    becomes the attachment's. The frontend calls this after the bill/receipt
    is created (spec §6.5); sales receipts attach as entity_type='invoice'."""
    if body.entity_type not in ("invoice", "bill", "expense"):
        raise HTTPException(
            status_code=400,
            detail="entity_type must be 'invoice', 'bill' or 'expense'",
        )

    intake = ocr_service.intake_file(db, intake_id)
    if intake is None:
        raise HTTPException(
            status_code=404,
            detail="Scan not found or expired — scan the receipt again",
        )

    if intake.scan_state in ("waiting", "scanning"):
        raise HTTPException(status_code=409, detail="Scanning")

    if body.entity_type == "invoice":
        entity = db.query(Invoice).filter(Invoice.id == body.entity_id).first()
    elif body.entity_type == "expense":
        entity = (
            db.query(Transaction)
            .filter(
                Transaction.id == body.entity_id,
                Transaction.source_type == "expense",
            )
            .first()
        )
    else:
        entity = db.query(Bill).filter(Bill.id == body.entity_id).first()
    if entity is None:
        raise HTTPException(
            status_code=404,
            detail=f"{body.entity_type} {body.entity_id} not found",
        )

    # Original filename is user input — sanitize it. Two scans of the same
    # name are two stored files, so no prefix is needed to keep them apart.
    safe_filename = _sanitize_filename(intake.original_name or "receipt")
    attachment = file_store.attach_stored(
        db, intake, body.entity_type, body.entity_id, safe_filename
    )
    db.commit()
    db.refresh(attachment)
    return attachment


def _intake_image_bytes(intake: dict) -> bytes:
    """The intake as image bytes: PDFs rasterize (page 1) so the canvas and
    region OCR share one coordinate space; images pass through."""
    if (intake.get("mime_type") or "").lower() == "application/pdf":
        png, _pages = ocr_service.rasterize_pdf(intake["data"])
        return png
    return intake["data"]


@router.get("/intake/{intake_id}/image")
def intake_image(intake_id: str, db: Session = Depends(get_db)):
    """Serve the stored scan as a PNG/image for the box-to-fix canvas.
    Auth'd like everything else; the intake id is unguessable and expiring,
    but this endpoint still sits behind the session like the rest."""
    intake = ocr_service.get_intake(db, intake_id)
    if intake is None:
        raise HTTPException(
            status_code=404,
            detail="Scan not found or expired — scan the receipt again",
        )
    mime = (intake.get("mime_type") or "").lower()
    if mime == "application/pdf":
        try:
            data = _intake_image_bytes(intake)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        mime = "image/png"
    else:
        data = intake["data"]
    from fastapi.responses import Response

    return Response(content=data, media_type=mime)


@router.post("/intake/{intake_id}/region", response_model=OcrRegionResponse)
@limiter.limit("60/minute")
def ocr_intake_region(
    intake_id: str,
    body: OcrRegionRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """OCR one user-drawn rectangle of a stored scan with field-aware
    settings (crop + upscale + contrast + single-line PSM + charset). The
    canvas calls this when the operator adjusts or draws a box."""
    intake = ocr_service.get_intake(db, intake_id)
    if intake is None:
        raise HTTPException(
            status_code=404,
            detail="Scan not found or expired — scan the receipt again",
        )
    engine = ocr_engines.get_engine(get_setting_raw(db, "ocr_engine"))
    reason = engine.unavailable_reason()
    if reason:
        raise HTTPException(status_code=400, detail=reason)
    try:
        image_data = _intake_image_bytes(intake)
        result = ocr_regions.ocr_region(
            image_data,
            left=body.left,
            top=body.top,
            width=body.width,
            height=body.height,
            field_type=body.field_type,
            engine=engine,
        )
    except ocr_regions.RegionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ocr_service.OCRRuntimeError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not read that region — try a larger box. ({exc})",
        )

    # v3 template memory: an operator-blessed read teaches the merchant
    # template (anchor-relative box). Fails closed — a save miss never
    # breaks the read that just succeeded.
    template_saved = False
    if body.save_template and body.merchant and body.field_key and result.get("value"):
        try:
            page = engine.recognize(image_data)
            words = [vars(w) for w in page.words]
            if words:
                # A corrected merchant box should teach the template under
                # the value the operator just blessed, not the stale scan.
                merchant_name = (
                    result["value"] if body.field_key == "merchant" else body.merchant
                )
                template_saved = ocr_template_store.record_correction(
                    db,
                    merchant_name,
                    body.field_key,
                    {
                        "left": body.left,
                        "top": body.top,
                        "width": body.width,
                        "height": body.height,
                    },
                    words,
                )
        except Exception:
            logger.debug("template save skipped", exc_info=True)
    return OcrRegionResponse(**result, template_saved=template_saved)


@router.delete("/intake/{intake_id}")
def discard_intake(intake_id: str, db: Session = Depends(get_db)):
    """Discard a pending scan (modal cancel / unsaved form), bytes and all.
    Idempotent."""
    ocr_service.delete_intake(db, intake_id)
    return {"status": "deleted"}
