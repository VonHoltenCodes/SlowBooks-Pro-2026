from datetime import date as dt_date
from typing import Optional

from pydantic import BaseModel
from app.schemas.common import StrictModel, WholeCents
from app.schemas.attachments import PendingAttachmentIds


class CCChargeCreate(StrictModel):
    date: dt_date
    payee: Optional[str] = None
    account_id: int
    # the card (a liability account; default 2100 Credit Card)
    card_account_id: Optional[int] = None
    amount: WholeCents("A charge amount")
    memo: Optional[str] = None
    reference: Optional[str] = None
    class_id: Optional[int] = None
    job_id: Optional[int] = None
    # billable to the job's customer: Add job costs on an invoice offers it (#1206)
    is_billable: bool = False
    function: Optional[str] = None  # nonprofit: program | management | fundraising
    # Files attached on the form before this first save (#796)
    pending_attachments: PendingAttachmentIds = []


class CCChargeResponse(BaseModel):
    id: int
    date: dt_date
    payee: str = ""
    account_name: str = ""
    amount: float
    memo: str = ""
    reference: str = ""
