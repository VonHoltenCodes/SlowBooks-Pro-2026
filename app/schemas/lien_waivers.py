from datetime import date as dt_date, datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.schemas.attachments import PendingAttachmentIds
from app.schemas.common import MAX_LINE_AMOUNT, StrictModel, WholeCents

WaiverType = Literal[
    "conditional_progress",
    "unconditional_progress",
    "conditional_final",
    "unconditional_final",
]


class LienWaiverCreate(StrictModel):
    """A waiver for one payment and job. The amount is the part of the payment
    applied to that job's invoices; `job_id` may be left out when the payment
    pays one job's invoices only, and must be given when it spans more than
    one. The application comes from the job's invoice; the through date
    defaults to the application's period (else the payment's date)."""

    payment_id: int
    job_id: Optional[int] = None
    waiver_type: WaiverType
    through_date: Optional[dt_date] = None
    signed_by: Optional[str] = Field(None, max_length=100)
    notes: Optional[str] = None


class LienWaiverOut(BaseModel):
    id: int
    payment_id: int
    job_id: Optional[int] = None
    pay_application_id: Optional[int] = None
    waiver_type: str
    amount: Decimal
    through_date: Optional[dt_date] = None
    signed_by: Optional[str] = None
    notes: Optional[str] = None
    created_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


# ── Lien waivers received (#1569) ─────────────────────────────────────────

NoticeKind = Literal["preliminary", "intent_to_lien", "lien_claim", "other"]


def _amount(label: str, v, required: bool):
    if v is None:
        if required:
            raise ValueError(f"{label} is required.")
        return v
    if v < 0:
        raise ValueError(f"{label} can't be negative.")
    if v > MAX_LINE_AMOUNT:
        raise ValueError(f"{label} must be {MAX_LINE_AMOUNT:,} or less.")
    return v


class _WaiverChecks(StrictModel):
    @field_validator("amount", check_fields=False)
    @classmethod
    def _amount_ok(cls, v):
        return _amount("The waiver's amount", v, False)

    @field_validator("signed_by", check_fields=False)
    @classmethod
    def _signed_by(cls, v):
        return _trimmed(v)


def _trimmed(v):
    if v is None:
        return v
    v = str(v).strip()
    return v or None


class IncomingLienWaiverCreate(_WaiverChecks):
    """A waiver a sub or supplier gave us. `job_id`, `purchase_order_id`
    may be left out when `bill_id` names a bill that has them; a bill,
    purchase order or job named must be the vendor's / agree with each
    other. The signed paper is attached with the waiver by naming it in
    `pending_attachments`, or afterwards through
    POST /api/attachments/incoming_lien_waiver/{id}."""

    vendor_id: int = Field(ge=1)
    job_id: Optional[int] = Field(None, ge=1)
    bill_id: Optional[int] = Field(None, ge=1)
    purchase_order_id: Optional[int] = Field(None, ge=1)
    waiver_type: WaiverType
    amount: WholeCents("The waiver's amount")
    through_date: Optional[dt_date] = None
    received_date: Optional[dt_date] = None
    signed_by: Optional[str] = Field(None, max_length=100)
    notes: Optional[str] = Field(None, max_length=4000)
    # The signed paper, uploaded before the waiver is recorded: the ids
    # POST /api/attachments/pending gave, attached to the new waiver.
    pending_attachments: PendingAttachmentIds = []


class IncomingLienWaiverUpdate(_WaiverChecks):
    """Edit a waiver received: a field left out is unchanged."""

    job_id: Optional[int] = Field(None, ge=1)
    bill_id: Optional[int] = Field(None, ge=1)
    purchase_order_id: Optional[int] = Field(None, ge=1)
    waiver_type: Optional[WaiverType] = None
    amount: Optional[WholeCents("The waiver's amount")] = None
    through_date: Optional[dt_date] = None
    received_date: Optional[dt_date] = None
    signed_by: Optional[str] = Field(None, max_length=100)
    notes: Optional[str] = Field(None, max_length=4000)


class IncomingLienWaiverOut(BaseModel):
    id: int
    vendor_id: int
    vendor_name: Optional[str] = None
    job_id: Optional[int] = None
    job_name: Optional[str] = None
    bill_id: Optional[int] = None
    bill_number: Optional[str] = None
    purchase_order_id: Optional[int] = None
    po_number: Optional[str] = None
    waiver_type: str
    amount: Decimal
    through_date: Optional[dt_date] = None
    received_date: dt_date
    signed_by: Optional[str] = None
    notes: Optional[str] = None
    # how many files are attached (the signed paper)
    attachment_count: int = 0
    created_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class _NoticeChecks(StrictModel):
    @field_validator("amount", check_fields=False)
    @classmethod
    def _amount_ok(cls, v):
        return _amount("The notice's amount", v, False)

    @field_validator("sender_name", check_fields=False)
    @classmethod
    def _sender(cls, v):
        return _trimmed(v)


class LienNoticeCreate(_NoticeChecks):
    """A lien notice received on a job: who sent it (a vendor, or a name),
    the kind, the date on it and the day it came in, as typed. SlowBooks
    Pro works out no deadline from them."""

    job_id: int = Field(ge=1)
    vendor_id: Optional[int] = Field(None, ge=1)
    sender_name: Optional[str] = Field(None, max_length=200)
    notice_kind: NoticeKind
    notice_date: Optional[dt_date] = None
    received_date: Optional[dt_date] = None
    amount: Optional[WholeCents("The notice's amount")] = None
    notes: Optional[str] = Field(None, max_length=4000)
    # A second-tier party's notice (2.33.1): the Sub the sender works for,
    # and the sender's ask to be paid by joint check (needs the Sub).
    subcontractor_id: Optional[int] = Field(None, ge=1)
    joint_check: bool = False
    # The notice itself, uploaded before it is recorded: the ids
    # POST /api/attachments/pending gave, attached to the new notice.
    pending_attachments: PendingAttachmentIds = []


class LienNoticeUpdate(_NoticeChecks):
    vendor_id: Optional[int] = Field(None, ge=1)
    sender_name: Optional[str] = Field(None, max_length=200)
    notice_kind: Optional[NoticeKind] = None
    notice_date: Optional[dt_date] = None
    received_date: Optional[dt_date] = None
    amount: Optional[WholeCents("The notice's amount")] = None
    notes: Optional[str] = Field(None, max_length=4000)
    subcontractor_id: Optional[int] = Field(None, ge=1)
    joint_check: Optional[bool] = None


class LienNoticeOut(BaseModel):
    id: int
    job_id: int
    job_name: Optional[str] = None
    vendor_id: Optional[int] = None
    vendor_name: Optional[str] = None
    sender_name: Optional[str] = None
    notice_kind: str
    notice_date: Optional[dt_date] = None
    received_date: dt_date
    amount: Optional[Decimal] = None
    notes: Optional[str] = None
    # the Sub the sender works for, and whether a joint check was asked for
    subcontractor_id: Optional[int] = None
    subcontractor_name: Optional[str] = None
    joint_check: bool = False
    attachment_count: int = 0
    created_at: Optional[datetime] = None

    model_config = {"from_attributes": True}
