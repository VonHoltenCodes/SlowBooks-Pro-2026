"""The contact a document is addressed to: its "Attn:" line (#1231).

An invoice (a sales receipt is one), an estimate and a credit memo may pick
one of its customer's contacts, and a purchase order one of its vendor's:
``contact_id`` on the document. The contact's name is kept beside it as
text when the pick is saved (``contact_name``), so an issued document
prints the name it was issued with whatever later happens to the contact:
renamed, made inactive, or its row gone (``contact_id`` is then cleared by
the foreign key and the name stays).

Who an emailed document goes to is not changed by it: the Receives boxes
choose the To and CC (services/contacts.py); the Attn line only says whom
the paper is for.
"""

from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.contacts import Contact, Vendor
from app.services.contacts import contact_or_404

FIELD = "contact_id"


def take(values: dict) -> tuple[bool, int | None]:
    """Take the pick out of a request's values before the rest are set on
    the document: (whether it was sent, the contact id)."""
    if FIELD not in values:
        return False, None
    return True, values.pop(FIELD)


def _clear(doc) -> None:
    doc.contact_id = None
    doc.contact_name = None


def settle(
    db: Session,
    doc,
    owner,
    sent: bool,
    contact_id: int | None,
    owner_moved: bool = False,
) -> None:
    """Put the pick on `doc`, whose customer (or vendor) is `owner`.

    Not sent: the document keeps what it has, unless `owner_moved` (an edit
    that moved it to another customer or vendor), which clears it, the
    contact being the old one's. Sent as null: cleared. The contact already
    on the document keeps the name saved with it, inactive or renamed since.
    Another contact must be one of the owner's (404 otherwise, as a contact
    route answers) and active (422); its name as the lists show it is
    saved."""
    if not sent or contact_id is None:
        if sent or owner_moved:
            _clear(doc)
        return
    if contact_id == doc.contact_id and not owner_moved:
        if not doc.contact_name and doc.contact is not None:
            doc.contact_name = _name(doc.contact)
        return
    column = Contact.vendor_id if isinstance(owner, Vendor) else Contact.customer_id
    contact = contact_or_404(db, column, owner.id, contact_id)
    if contact.is_active is False:
        kind = "vendor" if isinstance(owner, Vendor) else "customer"
        raise HTTPException(
            status_code=422,
            detail=(
                f"That contact is inactive. Make the contact active again on "
                f"the {kind}'s page, or pick another for Attn."
            ),
        )
    doc.contact_id = contact.id
    doc.contact_name = _name(contact)


def for_new(db: Session, owner, contact_id: int | None) -> dict:
    """A new document's pick, checked: its ``contact_id`` and
    ``contact_name``."""
    probe = SimpleNamespace(contact_id=None, contact_name=None, contact=None)
    settle(db, probe, owner, contact_id is not None, contact_id)
    return {"contact_id": probe.contact_id, "contact_name": probe.contact_name}


def check_edit(db: Session, doc, owner, values: dict) -> None:
    """An edit's pick, checked before anything changes: `values` are the
    request's changes and `owner` the customer (or vendor) the document has
    after them. When the pick changes, ``contact_id`` and ``contact_name``
    in `values` are what to set; otherwise neither is there."""
    sent, contact_id = take(values)
    owner_moved = owner.id != (
        doc.vendor_id if isinstance(owner, Vendor) else doc.customer_id
    )
    if not sent and not owner_moved:
        return
    probe = SimpleNamespace(
        contact_id=doc.contact_id, contact_name=doc.contact_name, contact=doc.contact
    )
    settle(db, probe, owner, sent, contact_id, owner_moved)
    values["contact_id"], values["contact_name"] = probe.contact_id, probe.contact_name


def _name(contact: Contact) -> str | None:
    return (contact.display_name or contact.email or "")[:200] or None


def printed_name(doc) -> str | None:
    """The name the document's Attn line reads: the one saved with the pick,
    else (a pick saved before the name was kept) the contact's own."""
    saved = getattr(doc, "contact_name", None)
    if saved:
        return saved
    contact = getattr(doc, "contact", None)
    return _name(contact) if contact is not None else None
