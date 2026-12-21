"""Attention (#1231): the contact a document is addressed to.

An invoice, a sales receipt, an estimate or a credit memo may name one of
its customer's contacts, and a purchase order one of its vendor's: the
document's "Attn:" line. The contact's name is kept on the document as
text when the contact is picked (``attn_name``), so an issued document
reads the same whatever later happens to the contact: renamed, made
inactive, or its row gone (``attn_contact_id`` is then cleared and the name
stays).

Who an emailed document goes to is not changed by it: the Receives boxes
choose the To and CC (services/contacts.py), and Attention only says whom
the paper is for.
"""

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.contacts import Contact
from app.services.contacts import owner_column

FIELD = "attn_contact_id"


def take(values: dict) -> tuple[bool, int | None]:
    """Take the Attention pick out of a request's values before the rest
    are set on the document: (whether it was sent, the contact id)."""
    if FIELD not in values:
        return False, None
    return True, values.pop(FIELD)


def _refuse(sentence: str):
    raise HTTPException(status_code=422, detail=sentence)


def settle(
    db: Session,
    doc,
    owner,
    sent: bool,
    contact_id: int | None,
    owner_moved: bool = False,
) -> None:
    """Put the Attention pick on `doc`, whose customer (or vendor) is
    `owner`.

    Sent: none clears it; the contact already on the document keeps the
    name saved with it; another contact must be an active one of the
    owner's, and its name as the lists show it is saved. Not sent: the
    document keeps what it has, unless `owner_moved` (an edit that moved it
    to another customer or vendor), which clears it, since the contact was
    the old owner's."""
    if not sent:
        if owner_moved:
            doc.attn_contact_id = None
            doc.attn_name = None
        return
    if contact_id is None:
        doc.attn_contact_id = None
        doc.attn_name = None
        return
    if contact_id == doc.attn_contact_id and not owner_moved:
        return
    kind = "vendor" if owner_column(owner) is Contact.vendor_id else "customer"
    contact = (
        db.query(Contact)
        .filter(Contact.id == contact_id, owner_column(owner) == owner.id)
        .first()
    )
    if contact is None:
        _refuse(
            f"That contact is not one of this {kind}'s contacts. Pick one of "
            f"the {kind}'s contacts for Attention, or none."
        )
    if contact.is_active is False:
        _refuse(
            "That contact is inactive. Make the contact active again on the "
            f"{kind}'s page, or pick another for Attention."
        )
    doc.attn_contact_id = contact.id
    doc.attn_name = (contact.display_name or "")[:200] or None
