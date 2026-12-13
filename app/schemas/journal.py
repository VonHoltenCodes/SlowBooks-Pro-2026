from datetime import date as dt_date
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, field_validator
from app.models.transactions import BASES
from app.schemas.common import StrictModel, clean_line_cost_type
from app.schemas.attachments import PendingAttachmentIds


class JournalLineCreate(StrictModel):
    account_id: int
    job_id: Optional[int] = None
    class_id: Optional[int] = None
    cost_code_id: Optional[int] = None
    cost_type: Optional[str] = None
    function: Optional[str] = None
    is_billable: bool = False
    debit: Decimal = Decimal("0")
    credit: Decimal = Decimal("0")

    _cost_type = field_validator("cost_type")(clean_line_cost_type)

    @field_validator("debit", "credit")
    @classmethod
    def _cents(cls, value: Decimal) -> Decimal:
        # the ledger holds two decimals; a sub-cent amount that balanced on
        # paper could be stored a cent out (#286), so it is refused here
        if value != value.quantize(Decimal("0.01")):
            raise ValueError("Amounts are in cents: at most two decimal places.")
        return value

    description: Optional[str] = None


class JournalLineResponse(BaseModel):
    id: int
    account_id: int
    account_name: str = ""
    # the account by its path ("Rental One: Insurance"), as the journal
    # form's account list names it, for the entry's view (#1502)
    account_path: str = ""
    account_number: str = ""
    job_id: Optional[int] = None
    # the line's job by its "Customer: Job" name, for the entry's view (#672)
    job_name: str = ""
    class_id: Optional[int] = None
    cost_code_id: Optional[int] = None
    cost_type: Optional[str] = None
    function: Optional[str] = None
    is_billable: bool = False
    debit: float
    credit: float
    description: str = ""


class JournalEntryCreate(StrictModel):
    date: dt_date
    description: str
    reference: Optional[str] = None
    class_id: Optional[int] = None
    job_id: Optional[int] = None
    # An adjusting entry (#341). Left out, an accountant's sign-in posts
    # adjusting entries and every other sign-in posts ordinary ones.
    is_adjusting: Optional[bool] = None
    # Which reports the entry counts on (#483): "both" (the default),
    # "accrual" (accrual reports only, e.g. an opening A/R balance) or
    # "cash" (cash reports only). On an edit, left out keeps the entry's.
    basis: Optional[str] = None
    lines: list[JournalLineCreate]
    # Files attached on the form before this first save (#881, as #796):
    # the ids POST /api/attachments/pending gave.
    pending_attachments: PendingAttachmentIds = []

    @field_validator("basis")
    @classmethod
    def _basis(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in BASES:
            raise ValueError(f"basis must be one of {', '.join(BASES)}")
        return value


class JournalEntryUpdate(JournalEntryCreate):
    """The journal form's fields again, to rewrite a hand-entered entry in
    place from the register (#388). An entry a completed reconciliation
    holds keeps its amount and date; a change that moves an amount between
    accounts in that period is refused with 409 until `confirm_reconciled`
    is true."""

    confirm_reconciled: bool = False


class JournalEntryResponse(BaseModel):
    id: int
    date: dt_date
    description: str
    reference: str = ""
    class_id: Optional[int] = None
    job_id: Optional[int] = None
    source_type: str = ""
    # an import's own word for the row (#663): QuickBooks' "Check"
    source_kind: str = ""
    # an invoice entry's own document (Pledge, Invoice) on a nonprofit, for
    # its Type; None otherwise
    doc_label: Optional[str] = None
    # Whether a hand-entered entry opens for editing from the register
    # (#388), the statement date of the completed reconciliation that holds
    # it when one does, the sentence the form shows about it, and — after an
    # edit — the lines that lost their cleared mark and a note that says so.
    editable: bool = False
    reconciled_on: Optional[dt_date] = None
    reconciled_note: Optional[str] = None
    uncleared: list[dict] = []
    note: Optional[str] = None
    # An accountant's adjustment, and the sign-in that posted the entry
    # (#340, #341); documents' postings carry neither.
    is_adjusting: bool = False
    posted_by: str = ""
    # The reports the entry counts on: both, accrual or cash (#483)
    basis: str = "both"
    lines: list[JournalLineResponse] = []
    total_debit: float = 0
    total_credit: float = 0
    # A reversing entry stands against it (its own void, or its document's):
    # the page shows "Voided" instead of offering Void again.
    voided: bool = False
    # The page may offer Void: a journal of its own (hand-typed, imported,
    # the opening balances), not a reversal, not voided. The route decides.
    voidable: bool = False
    # A bank entry's register: the bank or card account it was posted
    # from, so the page can say where it is edited. Empty for the rest.
    register_account_id: Optional[int] = None
    register_account_name: str = ""
    # Void-and-replace (#689): a card charge or transfer (each viewed as its
    # journal entry) the entry replaced, and the one that replaced it.
    replaces_id: Optional[int] = None
    replaced_by_id: Optional[int] = None


class JournalListResponse(BaseModel):
    """One page of the Journal Entries list (#817): the entries on it, how
    many the filter holds in all, where the page starts and how long it is,
    and the date range the list was read over (the current fiscal year when
    the request names neither end)."""

    entries: list[JournalEntryResponse] = []
    total: int = 0
    skip: int = 0
    limit: int = 100
    start_date: Optional[dt_date] = None
    end_date: Optional[dt_date] = None
    # true when the range is the fiscal-year default, not one asked for
    default_range: bool = False
