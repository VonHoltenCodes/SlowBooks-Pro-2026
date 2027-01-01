from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from app.services.record_version import SaveGuard
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.bills import Bill, BillPayment, BillStatus
from app.models.contacts import Contact, Vendor
from app.schemas.contacts import (
    ContactResponse,
    SendToResponse,
    VendorContactCreate,
    VendorComplianceResponse,
    VendorComplianceUpdate,
    VendorContactUpdate,
    VendorCreate,
    VendorResponse,
    VendorUpdate,
)
from app.routes._helpers import get_or_404, reject_null_updates
from app.services import api_packs
from app.services.terminology import said
from app.services.contact_balances import ZERO, vendor_balances
from app.services.contacts import (
    apply_contact,
    contact_matches,
    contact_or_404,
    contacts_of,
    send_addresses,
)
from app.services.duplicate_detection import find_duplicates
from app.services.form_1099 import (
    clear_misc_box_unless_misc,
    clear_type_unless_1099,
    normalize_misc_box,
)
from app.services.vendor_bank_rule import set_vendor_rule, vendor_rules
from app.services.vendor_payments import bank_entries_for, vendor_payment_history

router = APIRouter(prefix="/api/vendors", tags=["vendors"])


def clear_sub_fields_unless_sub(vendor: Vendor) -> None:
    """The license and certificate-of-insurance fields describe a
    subcontractor; on any other vendor they are cleared rather than kept
    as data the forms would never show (mirrors clear_type_unless_1099)."""
    if vendor.vendor_type != "sub":
        vendor.license_number = None
        vendor.coi_carrier = None
        vendor.coi_policy_number = None
        vendor.coi_expires = None


def nec_for_sub(vendor: Vendor) -> None:
    """Turn on 1099-NEC when a vendor is first marked a Sub — a sub's labor
    is reportable — but only when its 1099 type is still blank, so a Sub
    already on 1099-MISC (or INT/DIV) keeps it. Call this on the transition
    into Sub, never on every write: an incorporated Sub taken off 1099 later
    must stay off. Mirrors the vendor form's toggleSubFields (#431)."""
    if vendor.vendor_type == "sub" and not vendor.vendor_1099_type:
        vendor.is_1099_vendor = True
        vendor.vendor_1099_type = "NEC"


def _responses(db: Session, vendors: list[Vendor]) -> list[VendorResponse]:
    """The vendors with what is owed to each, summed from the open bills,
    credits and unapplied payments (Vendor.balance is never written), and
    each one's contacts (#1231), read in one query for the page."""
    balances = vendor_balances(db, [v.id for v in vendors])
    contacts = contacts_of(db, Contact.vendor_id, [v.id for v in vendors])
    rules = vendor_rules(db, [v.id for v in vendors])
    out = []
    for v in vendors:
        resp = VendorResponse.model_validate(v)
        resp.balance = balances.get(v.id, ZERO)
        if v.id in rules:
            resp.bank_feed_rule = True
            resp.bank_rule_id = rules[v.id].id
        resp.contacts = [
            ContactResponse.model_validate(p) for p in contacts.get(v.id, ())
        ]
        out.append(resp)
    return out


def _response(db: Session, vendor: Vendor) -> VendorResponse:
    """One vendor, with the balance as of today beside the balance: the two
    differ when a document is dated ahead, and the page says so (#1843)."""
    resp = _responses(db, [vendor])[0]
    resp.balance_today = vendor_balances(db, [vendor.id], as_of=date.today()).get(
        vendor.id, ZERO
    )
    return resp


def _for_caller(request: Request, vendors: list[VendorResponse]) -> list:
    """A token limited to a pack that withholds the tax ID (receipt capture,
    #1829) reads vendors without it."""
    if api_packs.withheld(request, api_packs.VENDOR_TAX_ID):
        for v in vendors:
            v.tax_id = None
    return vendors


@router.get("", response_model=list[VendorResponse])
def list_vendors(
    request: Request,
    active_only: bool = False,
    inactive_only: bool = False,
    search: str = None,
    db: Session = Depends(get_db),
):
    q = db.query(Vendor)
    if active_only:
        q = q.filter(Vendor.is_active)
    if inactive_only:  # the list page's Inactive view (#210)
        q = q.filter(Vendor.is_active.is_(False))
    # name, company, email or phone, as the list's box filters (#569), and
    # the name, title or email of one of the vendor's contacts (#1231)
    if search:
        like = f"%{search}%"
        q = q.filter(
            or_(
                Vendor.name.ilike(like),
                Vendor.company.ilike(like),
                Vendor.email.ilike(like),
                Vendor.phone.ilike(like),
                Vendor.id.in_(contact_matches(db, Contact.vendor_id, like)),
            )
        )
    return _for_caller(request, _responses(db, q.order_by(Vendor.name).all()))


@router.get("/check-duplicate")
def check_duplicate(
    name: str = Query(..., min_length=1), db: Session = Depends(get_db)
):
    """Phase 11: standalone duplicate-check endpoint for pre-submit UI warnings."""
    existing = db.query(Vendor).filter(Vendor.is_active == True).all()  # noqa
    return {"duplicates": find_duplicates(name, existing)}


# The license and certificate fields, a subcontractor's alone.
_SUB_COMPLIANCE = ("license_number", "coi_carrier", "coi_policy_number", "coi_expires")


def _compliance(vendor: Vendor) -> VendorComplianceResponse:
    resp = VendorComplianceResponse.model_validate(vendor)
    resp.w9_on_file = bool(vendor.w9_on_file)
    return resp


@router.get("/compliance", response_model=list[VendorComplianceResponse])
def list_vendor_compliance(
    active_only: bool = False,
    subs_only: bool = False,
    db: Session = Depends(get_db),
):
    """Every vendor's paperwork facts (the W-9, the trade license, the
    certificate of insurance and the day it runs out), by name. Only the
    vendor's id, name and those facts: no tax ID, address, balance or notes.
    `subs_only` lists the subcontractors alone."""
    q = db.query(Vendor)
    if active_only:
        q = q.filter(Vendor.is_active)
    if subs_only:
        q = q.filter(Vendor.vendor_type == "sub")
    return [_compliance(v) for v in q.order_by(Vendor.name, Vendor.id).all()]


@router.get("/{vendor_id}/compliance", response_model=VendorComplianceResponse)
def get_vendor_compliance(vendor_id: int, db: Session = Depends(get_db)):
    """One vendor's paperwork facts (the W-9, the trade license, the
    certificate of insurance and the day it runs out). Only the vendor's id,
    name and those facts: no tax ID, address, balance or notes."""
    return _compliance(get_or_404(db, Vendor, vendor_id))


@router.patch("/{vendor_id}/compliance", response_model=VendorComplianceResponse)
def update_vendor_compliance(
    vendor_id: int, data: VendorComplianceUpdate, db: Session = Depends(get_db)
):
    """Change a vendor's paperwork facts and nothing else of the vendor:
    `w9_on_file`, `license_number`, `coi_carrier`, `coi_policy_number`,
    `coi_expires`. A field left out stays as it is; any other field is
    refused. The license and certificate fields are a subcontractor's, so
    they are refused on a vendor not marked one. Answers with the vendor's
    id, name and the facts as they now stand, never the tax ID."""
    vendor = get_or_404(db, Vendor, vendor_id)
    changes = data.model_dump(exclude_unset=True)
    if "w9_on_file" in changes and changes["w9_on_file"] is None:
        raise HTTPException(
            status_code=422, detail="w9_on_file is true or false, not null."
        )
    if vendor.vendor_type != "sub":
        # the vendor edit clears these on a vendor that is not a
        # subcontractor; here that would answer "saved" and keep nothing
        given = [f for f in _SUB_COMPLIANCE if changes.get(f) is not None]
        if given:
            raise HTTPException(
                status_code=422,
                detail=said(
                    "{} is not marked a subcontractor, so it carries no {}. "
                    "Mark the vendor a subcontractor on its form first.",
                    vendor.name,
                    ", ".join(given),
                ),
            )
    for key, val in changes.items():
        setattr(vendor, key, val)
    clear_sub_fields_unless_sub(vendor)
    # as a vendor edit: the open bills a fact now stands for are held, and a
    # hold whose paperwork is now on file is lifted (#1569)
    db.flush()
    from app.services import program_holds

    program_holds.place_for_vendors(db, [vendor.id])
    db.commit()
    db.refresh(vendor)
    return _compliance(vendor)


@router.get("/{vendor_id}", response_model=VendorResponse)
def get_vendor(vendor_id: int, request: Request, db: Session = Depends(get_db)):
    vendor = _response(db, get_or_404(db, Vendor, vendor_id))
    return _for_caller(request, [vendor])[0]


@router.post("", response_model=VendorResponse, status_code=201)
def create_vendor(
    data: VendorCreate,
    request: Request,
    force: bool = Query(False, description="Bypass duplicate-name warning"),
    db: Session = Depends(get_db),
):
    if not force:
        existing = db.query(Vendor).filter(Vendor.is_active == True).all()  # noqa
        dupes = find_duplicates(data.name, existing)
        if dupes:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "possible_duplicate",
                    "message": "A similarly-named vendor already exists. Pass ?force=true to create anyway.",
                    "duplicates": dupes,
                },
            )
    payload = data.model_dump()
    try:
        payload["vendor_1099_misc_box"] = normalize_misc_box(
            payload.get("vendor_1099_misc_box")
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    vendor = Vendor(**payload)
    # A new vendor marked a Sub turns on 1099-NEC, unless the client set the
    # 1099 answer itself — the form always does, and an API caller may say
    # "false" for an incorporated sub. Only an API create that leaves the
    # 1099 answer out gets the default.
    if "is_1099_vendor" not in data.model_dump(exclude_unset=True):
        nec_for_sub(vendor)
    clear_type_unless_1099(vendor)
    clear_misc_box_unless_misc(vendor)
    clear_sub_fields_unless_sub(vendor)
    db.add(vendor)
    if data.bank_feed_rule:
        db.flush()
        set_vendor_rule(db, vendor, True)
    db.commit()
    db.refresh(vendor)
    return _for_caller(request, [_response(db, vendor)])[0]


@router.put("/{vendor_id}", response_model=VendorResponse)
def update_vendor(
    vendor_id: int,
    data: VendorUpdate,
    request: Request,
    db: Session = Depends(get_db),
    guard: SaveGuard = Depends(),
):
    vendor = get_or_404(db, Vendor, vendor_id)
    guard.check(db, vendor)
    was_sub = vendor.vendor_type == "sub"
    update_data = reject_null_updates(Vendor, data.model_dump(exclude_unset=True))
    if "vendor_1099_misc_box" in update_data:
        try:
            update_data["vendor_1099_misc_box"] = normalize_misc_box(
                update_data["vendor_1099_misc_box"]
            )
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
    for key, val in update_data.items():
        setattr(vendor, key, val)
    # Marking a vendor a Sub for the first time turns on 1099-NEC (blank type
    # only). Re-saving a Sub, or saving one with 1099 deliberately off, is
    # left alone — the rule fires on the transition, not on every write.
    if "vendor_type" in update_data and not was_sub:
        nec_for_sub(vendor)
    clear_type_unless_1099(vendor)
    clear_misc_box_unless_misc(vendor)
    clear_sub_fields_unless_sub(vendor)
    if data.bank_feed_rule is not None:
        set_vendor_rule(db, vendor, data.bank_feed_rule)
    # a Sub's paperwork changed (a certificate date, the W-9): its open
    # bills a fact now stands for are held, when the company lets SlowBooks
    # Pro hold bills (#1569)
    db.flush()
    from app.services import program_holds

    program_holds.place_for_vendors(db, [vendor.id])
    db.commit()
    db.refresh(vendor)
    # the answer is read as the vendor is read: without the tax ID for a
    # token limited to a pack that withholds it
    return _for_caller(request, [_response(db, vendor)])[0]


@router.delete("/{vendor_id}")
def delete_vendor(vendor_id: int, db: Session = Depends(get_db)):
    vendor = get_or_404(db, Vendor, vendor_id)
    vendor.is_active = False
    db.commit()
    return {"message": "Vendor deactivated"}


@router.get("/{vendor_id}/contacts", response_model=list[ContactResponse])
def list_vendor_contacts(vendor_id: int, db: Session = Depends(get_db)):
    """The people at the vendor (#1231): the sales rep, the billing desk,
    support. Active ones first, the primary contact first among them, then
    in the order they were added; inactive contacts are listed too."""
    vendor = get_or_404(db, Vendor, vendor_id)
    return contacts_of(db, Contact.vendor_id, [vendor.id]).get(vendor.id, [])


@router.post("/{vendor_id}/contacts", response_model=ContactResponse, status_code=201)
def create_vendor_contact(
    vendor_id: int, data: VendorContactCreate, db: Session = Depends(get_db)
):
    """Add a person to the vendor."""
    vendor = get_or_404(db, Vendor, vendor_id)
    contact = apply_contact(db, Contact(vendor_id=vendor.id), data.model_dump())
    db.add(contact)
    db.commit()
    db.refresh(contact)
    return contact


@router.put("/{vendor_id}/contacts/{contact_id}", response_model=ContactResponse)
def update_vendor_contact(
    vendor_id: int,
    contact_id: int,
    data: VendorContactUpdate,
    db: Session = Depends(get_db),
):
    """Change a contact; only the fields sent change. ``is_active`` false
    keeps the contact, shown as inactive, and true brings it back."""
    get_or_404(db, Vendor, vendor_id)
    contact = contact_or_404(db, Contact.vendor_id, vendor_id, contact_id)
    values = reject_null_updates(Contact, data.model_dump(exclude_unset=True))
    apply_contact(db, contact, values)
    db.commit()
    db.refresh(contact)
    return contact


@router.delete("/{vendor_id}/contacts/{contact_id}")
def deactivate_vendor_contact(
    vendor_id: int, contact_id: int, db: Session = Depends(get_db)
):
    """Make a contact inactive. It is kept, for the record of who the
    person was; nothing is deleted."""
    get_or_404(db, Vendor, vendor_id)
    contact = contact_or_404(db, Contact.vendor_id, vendor_id, contact_id)
    apply_contact(db, contact, {"is_active": False})
    db.commit()
    return {"message": "Contact made inactive"}


@router.get("/{vendor_id}/send-to", response_model=SendToResponse)
def vendor_send_to(
    vendor_id: int,
    document: Literal["purchase_order"],
    db: Session = Depends(get_db),
):
    """Who an emailed purchase order goes to by default (#1231), as a
    customer's send-to answers for its documents: ``to`` is the vendor's
    own email, or, when it has none, its first active contact that
    receives invoices and estimates; ``cc`` is the other active contacts
    that do. The send window starts from this, and whoever sends can
    change it."""
    vendor = get_or_404(db, Vendor, vendor_id)
    to, cc = send_addresses(db, vendor, document)
    return {"to": to or None, "cc": cc}


@router.get("/{vendor_id}/bank-entries")
def vendor_bank_entries(
    vendor_id: int,
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """What was paid to this vendor straight from a bank or card account
    — lines added from a bank feed (#491) — newest first. The page reads
    them through the payment history now (#569); kept for API readers."""
    get_or_404(db, Vendor, vendor_id)
    return list(reversed(bank_entries_for(db, vendor_id, start_date, end_date)))


@router.get("/{vendor_id}/summary")
def vendor_summary(vendor_id: int, db: Session = Depends(get_db)):
    """What Enter Bill shows beside the form once a vendor is picked (#601):
    what is owed (the same figure as the vendor page and A/P aging), the last
    five bills and payments, and the vendor's notes."""
    vendor = get_or_404(db, Vendor, vendor_id)
    bills = (
        db.query(Bill)
        # a draft is listed, marked as one (Enter Bill shows it to keep the
        # same bill from being entered twice); the balance leaves it out
        .filter(Bill.vendor_id == vendor_id, Bill.status != BillStatus.VOID)
        .order_by(Bill.date.desc(), Bill.id.desc())
        .limit(5)
        .all()
    )
    payments = (
        db.query(BillPayment)
        .filter(BillPayment.vendor_id == vendor_id, BillPayment.is_voided.is_(False))
        .order_by(BillPayment.date.desc(), BillPayment.id.desc())
        .limit(5)
        .all()
    )
    return {
        "vendor_id": vendor.id,
        "name": vendor.name,
        "balance": str(vendor_balances(db, [vendor_id]).get(vendor_id, ZERO)),
        "notes": vendor.notes,
        "is_1099_vendor": bool(vendor.is_1099_vendor),
        "bills": [
            {
                "id": b.id,
                "date": b.date.isoformat(),
                "bill_number": b.bill_number,
                "total": str(b.total or ZERO),
                "balance_due": str(b.balance_due or ZERO),
                "status": b.status.value if b.status else None,
            }
            for b in bills
        ],
        "payments": [
            {
                "id": p.id,
                "date": p.date.isoformat(),
                "amount": str(p.amount),
                "method": p.method,
                "check_number": p.check_number,
            }
            for p in payments
        ],
    }


@router.get("/{vendor_id}/payment-history")
def vendor_payment_history_route(
    vendor_id: int,
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """Every bill payment, direct expense and bank-feed entry to the vendor
    (#569), oldest first with a running total, subtotals by kind, and the
    all-time total beside the range's. No dates is year to date; one date
    leaves the other side open."""
    get_or_404(db, Vendor, vendor_id)
    if start_date is None and end_date is None:
        today = date.today()
        start_date, end_date = date(today.year, 1, 1), today
    out = vendor_payment_history(db, vendor_id, start_date, end_date)
    out["all_time"] = vendor_payment_history(db, vendor_id)["total"]
    return out


@router.get("/{vendor_id}/payments/csv")
def vendor_payments_csv(
    request: Request,
    vendor_id: int,
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """The vendor's payment history as a CSV (#335, #569), through the CSV
    export service: what a client asks for ("how much have we paid them
    this year"). No dates is all time; the page sends its range."""
    from app.routes.csv import _csv_response
    from app.services.csv_export import export_vendor_payments
    from app.services.request_utils import file_name

    vendor = get_or_404(db, Vendor, vendor_id)
    # content_disposition makes the name safe for the header (ASCII fallback
    # plus filename*=UTF-8''…), so a non-Latin-1 vendor ("Łódź Supply") no
    # longer 500s; request lets the desktop shim get its inline header.
    return _csv_response(
        export_vendor_payments(db, vendor_id, start_date, end_date),
        file_name("Payments", vendor.name) + ".csv",
        request,
    )
