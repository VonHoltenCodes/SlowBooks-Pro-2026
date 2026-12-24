"""Admin-only grant management, plus one narrowly public capability exchange."""

import base64
import io
import json
from datetime import timezone

import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field, SecretStr
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.mobile_pairing import MobilePairing
from app.routes.api_tokens import _require_admin
from app.schemas.common import StrictModel
from app.services import accountants_copy, mobile_pairing, served_companies
from app.services.rate_limit import limiter
from app.services.auth import restore_under_way

router = APIRouter(tags=["mobile pairing"])


class PairingCreate(StrictModel):
    device_name: str = Field(min_length=1, max_length=60)


class PairingExchange(StrictModel):
    pairing_code: SecretStr
    company_file: str = Field(max_length=512)


def _context(request):
    try:
        origin = mobile_pairing.https_origin(
            f"{request.url.scheme}://{request.url.netloc}"
        )
        company = served_companies.current_file() or ""
        mobile_pairing.validate_company(company)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    if restore_under_way():
        raise HTTPException(status_code=503, detail="Company restore in progress")
    if accountants_copy.mode():
        raise HTTPException(
            status_code=403,
            detail="Mobile pairing is not available in accountant copies",
        )
    return origin, company


def _admin(request):
    # Explicit session check even if middleware is bypassed in a future route.
    if request.session.get("authenticated") is not True:
        raise HTTPException(status_code=401, detail="Administrator sign-in required")
    _require_admin(request)


def _out(db, row):
    return {
        "id": row.id,
        "device_name": row.device_name,
        "company_file": row.company_file,
        "created_at": row.created_at.replace(tzinfo=timezone.utc).isoformat(),
        "expires_at": row.expires_at.replace(tzinfo=timezone.utc).isoformat(),
        "status": mobile_pairing.status(db, row),
        "token_id": row.token_id,
    }


@router.post("/api/tokens/mobile-pairings", status_code=201)
@limiter.limit("10/minute")
def create(
    payload: PairingCreate,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    _admin(request)
    origin, company = _context(request)
    try:
        row, code = mobile_pairing.create_grant(
            db,
            payload.device_name,
            company,
            origin,
            request.session.get("username") or "operator",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    # QR is a JSON data payload, not a navigable URL containing a secret.
    pairing = json.dumps(
        {"version": 1, "origin": origin, "company_file": company, "pairing_code": code},
        separators=(",", ":"),
    )
    svg = io.BytesIO()
    qrcode.make(pairing, image_factory=qrcode.image.svg.SvgPathImage, border=4).save(
        svg
    )
    response.headers["Cache-Control"] = "no-store"
    return {
        **_out(db, row),
        "qr_payload": pairing,
        "qr_svg_base64": base64.b64encode(svg.getvalue()).decode("ascii"),
    }


@router.get("/api/tokens/mobile-pairings")
def list_devices(request: Request, response: Response, db: Session = Depends(get_db)):
    _admin(request)
    _, company = _context(request)
    response.headers["Cache-Control"] = "no-store"
    return [
        _out(db, row)
        for row in db.query(MobilePairing)
        .filter_by(company_file=company)
        .order_by(MobilePairing.created_at.desc())
        .all()
    ]


@router.post("/api/tokens/mobile-pairings/{pairing_id}/revoke")
def revoke(
    pairing_id: str, request: Request, response: Response, db: Session = Depends(get_db)
):
    _admin(request)
    _, company = _context(request)
    row = mobile_pairing.revoke(db, pairing_id, company)
    if row is None:
        raise HTTPException(status_code=404, detail="Device not found")
    response.headers["Cache-Control"] = "no-store"
    return _out(db, row)


@router.post("/api/mobile-pairing/exchange", status_code=201)
@limiter.limit("10/minute")
def exchange(
    payload: PairingExchange,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    # Capability-only route. A cookie must not override company selection.
    if request.headers.get("cookie") or request.headers.get("authorization"):
        raise HTTPException(
            status_code=400,
            detail="Pairing requires a fresh connection without cookies or authorization",
        )
    origin, company = _context(request)
    supplied = request.headers.getlist("X-SlowBooks-Company")
    if supplied != ([company] if company else []) or payload.company_file != company:
        raise HTTPException(status_code=401, detail="Pairing refused")
    result = mobile_pairing.redeem(
        db, payload.pairing_code.get_secret_value(), company, origin
    )
    if result is None:
        raise HTTPException(status_code=401, detail="Pairing refused")
    row, secret = result
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-SlowBooks-Company-Served"] = company
    return {
        "token": secret,
        "company_file": company,
        "device_id": row.id,
        "role": "readonly",
    }
