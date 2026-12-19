# ============================================================================
# Lien waivers received and lien notices received (#1569).
#
# /api/incoming-lien-waivers — the waivers subs and suppliers give us: who,
# the job, the bill (and the purchase order it was billed against), the
# kind, the through date, the amount, the day it came in. The signed paper
# is attached through /api/attachments/incoming_lien_waiver/{id}, the app's
# one validated upload path. An unconditional waiver is what clears a paid
# bill's "no unconditional waiver on file" fact (app/services/program_holds).
#
# /api/lien-notices — the lien notices a contractor receives on a job, with
# the dates the user typed from the paper. Nothing here computes a date or
# a deadline: lien periods are each state's law, and SlowBooks Pro does not
# present one it worked out.
#
# Roles: the server's RBAC (app.main) lets a bookkeeper and an administrator
# write, and every role read, as for bills and the waivers we give.
# ============================================================================

from datetime import date as _date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.attachments import Attachment
from app.models.bills import Bill
from app.models.contacts import Vendor
from app.models.jobs import Job
from app.models.lien_waivers import IncomingLienWaiver, LienNotice
from app.models.purchase_orders import PurchaseOrder
from app.routes._helpers import reject_null_updates
from app.schemas.lien_waivers import (
    IncomingLienWaiverCreate,
    IncomingLienWaiverOut,
    IncomingLienWaiverUpdate,
    LienNoticeCreate,
    LienNoticeOut,
    LienNoticeUpdate,
)
from app.services import file_store, program_holds

router = APIRouter(prefix="/api/incoming-lien-waivers", tags=["lien-waivers"])
notices_router = APIRouter(prefix="/api/lien-notices", tags=["lien-waivers"])

WAIVER_ENTITY = "incoming_lien_waiver"
NOTICE_ENTITY = "lien_notice"


def _attachment_counts(db: Session, entity_type: str, ids: list[int]) -> dict:
    if not ids:
        return {}
    return dict(
        db.query(Attachment.entity_id, func.count(Attachment.id))
        .filter(
            Attachment.entity_type == entity_type,
            Attachment.entity_id.in_(ids),
            Attachment.employee_id.is_(None),
        )
        .group_by(Attachment.entity_id)
        .all()
    )


def _remove_attachments(db: Session, entity_type: str, entity_id: int) -> None:
    """The record's files go with it, through the store that keeps them."""
    for row in (
        db.query(Attachment)
        .filter(
            Attachment.entity_type == entity_type,
            Attachment.entity_id == entity_id,
            Attachment.employee_id.is_(None),
        )
        .all()
    ):
        file_store.delete_attachment(db, row)


# ── Waivers received ─────────────────────────────────────────────────────


def _waiver_out(w: IncomingLienWaiver, counts: dict) -> IncomingLienWaiverOut:
    out = IncomingLienWaiverOut.model_validate(w)
    out.vendor_name = w.vendor.name if w.vendor else None
    out.job_name = w.job.name if w.job else None
    out.bill_number = w.bill.bill_number if w.bill else None
    out.po_number = w.purchase_order.po_number if w.purchase_order else None
    out.attachment_count = int(counts.get(w.id, 0))
    return out


def _get_waiver(db: Session, waiver_id: int) -> IncomingLienWaiver:
    w = db.get(IncomingLienWaiver, waiver_id)
    if w is None:
        raise HTTPException(status_code=404, detail="Lien waiver not found")
    return w


def _settle_links(db: Session, vendor: Vendor, fields: dict) -> dict:
    """The job, bill and purchase order a waiver names, checked against the
    vendor and each other: a bill or purchase order must be this vendor's,
    and a job named must be the bill's (or the purchase order's) own. A job
    or purchase order left out is taken from the bill."""
    bill = po = None
    if fields.get("bill_id") is not None:
        bill = db.get(Bill, fields["bill_id"])
        if bill is None:
            raise HTTPException(status_code=404, detail="Bill not found")
        if bill.vendor_id != vendor.id:
            raise HTTPException(
                status_code=400,
                detail=f"Bill {bill.bill_number} is not {vendor.name}'s.",
            )
    if fields.get("purchase_order_id") is not None:
        po = db.get(PurchaseOrder, fields["purchase_order_id"])
        if po is None:
            raise HTTPException(status_code=404, detail="Purchase order not found")
        if po.vendor_id != vendor.id:
            raise HTTPException(
                status_code=400,
                detail=f"Purchase order {po.po_number} is not {vendor.name}'s.",
            )
    if bill is not None:
        if po is None and bill.po_id and "purchase_order_id" not in fields:
            fields["purchase_order_id"] = bill.po_id
        elif po is not None and bill.po_id and bill.po_id != po.id:
            raise HTTPException(
                status_code=400,
                detail=f"Bill {bill.bill_number} was billed against another "
                "purchase order.",
            )
        if fields.get("job_id") is None and bill.job_id is not None:
            fields["job_id"] = bill.job_id
        elif (
            fields.get("job_id") is not None
            and bill.job_id is not None
            and fields["job_id"] != bill.job_id
        ):
            raise HTTPException(
                status_code=400,
                detail=f"Bill {bill.bill_number} is on another job.",
            )
    if fields.get("job_id") is None and po is not None and po.job_id is not None:
        fields["job_id"] = po.job_id
    if fields.get("job_id") is not None and db.get(Job, fields["job_id"]) is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return fields


def _vendors_changed(db: Session, vendor_ids) -> None:
    """A waiver taken away or changed may leave a paid bill without one:
    the vendor's open bills are held where a fact now stands, in a company
    that lets SlowBooks Pro hold bills. A waiver recorded or changed may
    settle one: a hold SlowBooks Pro placed for it is read again."""
    db.flush()
    program_holds.place_for_vendors(db, vendor_ids)


@router.get("", response_model=list[IncomingLienWaiverOut])
def list_incoming_lien_waivers(
    vendor_id: int | None = Query(None),
    job_id: int | None = Query(None),
    bill_id: int | None = Query(None),
    purchase_order_id: int | None = Query(None),
    db: Session = Depends(get_db),
):
    """Newest received first; filtered by any of vendor, job, bill and
    purchase order."""
    q = db.query(IncomingLienWaiver)
    if vendor_id is not None:
        q = q.filter(IncomingLienWaiver.vendor_id == vendor_id)
    if job_id is not None:
        q = q.filter(IncomingLienWaiver.job_id == job_id)
    if bill_id is not None:
        q = q.filter(IncomingLienWaiver.bill_id == bill_id)
    if purchase_order_id is not None:
        q = q.filter(IncomingLienWaiver.purchase_order_id == purchase_order_id)
    rows = q.order_by(
        IncomingLienWaiver.received_date.desc(), IncomingLienWaiver.id.desc()
    ).all()
    counts = _attachment_counts(db, WAIVER_ENTITY, [w.id for w in rows])
    return [_waiver_out(w, counts) for w in rows]


@router.get("/{waiver_id}", response_model=IncomingLienWaiverOut)
def get_incoming_lien_waiver(waiver_id: int, db: Session = Depends(get_db)):
    w = _get_waiver(db, waiver_id)
    return _waiver_out(w, _attachment_counts(db, WAIVER_ENTITY, [w.id]))


@router.post("", response_model=IncomingLienWaiverOut, status_code=201)
def create_incoming_lien_waiver(
    data: IncomingLienWaiverCreate, db: Session = Depends(get_db)
):
    vendor = db.get(Vendor, data.vendor_id)
    if vendor is None:
        raise HTTPException(status_code=404, detail="Vendor not found")
    fields = _settle_links(
        db, vendor, data.model_dump(exclude={"vendor_id"}, exclude_unset=True)
    )
    fields.setdefault("received_date", None)
    if fields["received_date"] is None:
        fields["received_date"] = _date.today()
    w = IncomingLienWaiver(vendor_id=vendor.id, **fields)
    db.add(w)
    # a waiver recorded may be the paper a hold SlowBooks Pro placed waits
    # for: that hold is lifted, or names only what is still missing
    _vendors_changed(db, [vendor.id])
    db.commit()
    db.refresh(w)
    return _waiver_out(w, {})


@router.put("/{waiver_id}", response_model=IncomingLienWaiverOut)
def update_incoming_lien_waiver(
    waiver_id: int, data: IncomingLienWaiverUpdate, db: Session = Depends(get_db)
):
    w = _get_waiver(db, waiver_id)
    sent = data.model_dump(exclude_unset=True)
    sent = reject_null_updates(
        IncomingLienWaiver,
        sent,
        allow_null=(
            "job_id",
            "bill_id",
            "purchase_order_id",
            "through_date",
            "signed_by",
            "notes",
        ),
    )
    links = {
        k: sent.get(k, getattr(w, k))
        for k in ("job_id", "bill_id", "purchase_order_id")
    }
    # a link the edit leaves out is kept as it is, not re-derived
    settled = _settle_links(db, w.vendor, dict(links))
    for k in ("job_id", "bill_id", "purchase_order_id"):
        sent[k] = settled.get(k)
    for key, value in sent.items():
        setattr(w, key, value)
    _vendors_changed(db, [w.vendor_id])
    db.commit()
    db.refresh(w)
    return _waiver_out(w, _attachment_counts(db, WAIVER_ENTITY, [w.id]))


@router.delete("/{waiver_id}")
def delete_incoming_lien_waiver(waiver_id: int, db: Session = Depends(get_db)):
    w = _get_waiver(db, waiver_id)
    vendor_id = w.vendor_id
    _remove_attachments(db, WAIVER_ENTITY, w.id)
    db.delete(w)
    _vendors_changed(db, [vendor_id])
    db.commit()
    return {"status": "deleted"}


# ── Lien notices received ────────────────────────────────────────────────


def _notice_out(n: LienNotice, counts: dict) -> LienNoticeOut:
    out = LienNoticeOut.model_validate(n)
    out.job_name = n.job.name if n.job else None
    out.vendor_name = n.vendor.name if n.vendor else None
    out.attachment_count = int(counts.get(n.id, 0))
    return out


def _get_notice(db: Session, notice_id: int) -> LienNotice:
    n = db.get(LienNotice, notice_id)
    if n is None:
        raise HTTPException(status_code=404, detail="Lien notice not found")
    return n


def _check_sender(db: Session, vendor_id, sender_name) -> None:
    if vendor_id is not None and db.get(Vendor, vendor_id) is None:
        raise HTTPException(status_code=404, detail="Vendor not found")
    if vendor_id is None and not sender_name:
        raise HTTPException(
            status_code=422,
            detail="Say who sent the notice: pick the vendor, or type the "
            "sender's name.",
        )


@notices_router.get("", response_model=list[LienNoticeOut])
def list_lien_notices(
    job_id: int | None = Query(None),
    vendor_id: int | None = Query(None),
    db: Session = Depends(get_db),
):
    q = db.query(LienNotice)
    if job_id is not None:
        q = q.filter(LienNotice.job_id == job_id)
    if vendor_id is not None:
        q = q.filter(LienNotice.vendor_id == vendor_id)
    rows = q.order_by(LienNotice.received_date.desc(), LienNotice.id.desc()).all()
    counts = _attachment_counts(db, NOTICE_ENTITY, [n.id for n in rows])
    return [_notice_out(n, counts) for n in rows]


@notices_router.get("/{notice_id}", response_model=LienNoticeOut)
def get_lien_notice(notice_id: int, db: Session = Depends(get_db)):
    n = _get_notice(db, notice_id)
    return _notice_out(n, _attachment_counts(db, NOTICE_ENTITY, [n.id]))


@notices_router.post("", response_model=LienNoticeOut, status_code=201)
def create_lien_notice(data: LienNoticeCreate, db: Session = Depends(get_db)):
    if db.get(Job, data.job_id) is None:
        raise HTTPException(status_code=404, detail="Job not found")
    _check_sender(db, data.vendor_id, data.sender_name)
    fields = data.model_dump()
    if fields.get("received_date") is None:
        fields["received_date"] = _date.today()
    n = LienNotice(**fields)
    db.add(n)
    db.commit()
    db.refresh(n)
    return _notice_out(n, {})


@notices_router.put("/{notice_id}", response_model=LienNoticeOut)
def update_lien_notice(
    notice_id: int, data: LienNoticeUpdate, db: Session = Depends(get_db)
):
    n = _get_notice(db, notice_id)
    sent = reject_null_updates(
        LienNotice,
        data.model_dump(exclude_unset=True),
        allow_null=("vendor_id", "sender_name", "notice_date", "amount", "notes"),
    )
    _check_sender(
        db,
        sent.get("vendor_id", n.vendor_id),
        sent.get("sender_name", n.sender_name),
    )
    for key, value in sent.items():
        setattr(n, key, value)
    db.commit()
    db.refresh(n)
    return _notice_out(n, _attachment_counts(db, NOTICE_ENTITY, [n.id]))


@notices_router.delete("/{notice_id}")
def delete_lien_notice(notice_id: int, db: Session = Depends(get_db)):
    n = _get_notice(db, notice_id)
    _remove_attachments(db, NOTICE_ENTITY, n.id)
    db.delete(n)
    db.commit()
    return {"status": "deleted"}
