"""Contacts (#1231): the people at a customer or a vendor, and who an
emailed document goes to.

A customer or vendor keeps its own email and phone; contacts sit beside
them, any number each. On a send the customer's own email is the To
address and every active contact flagged to receive that kind of document
is copied (CC). A customer with no email of its own is written to at its
first such contact, and the others are copied.

"First" is the order the lists show: the primary contact, then the order
the contacts were added in."""

import re

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.contacts import Contact

# The flag that decides each kind of emailed document. An estimate goes
# where invoices go, and a collection letter where reminders go: both are
# the same conversation with the same desk.
DOCUMENT_FLAGS = {
    "invoice": "receives_invoices",
    "estimate": "receives_invoices",
    "statement": "receives_statements",
    "reminder": "receives_reminders",
    "collection": "receives_reminders",
    # A purchase order, the one document emailed to a vendor, goes to the
    # vendor's contacts that receive invoices and estimates: the desk the
    # orders and their bills go through (2.33.1).
    "purchase_order": "receives_invoices",
}
RECEIVES = ("receives_invoices", "receives_statements", "receives_reminders")


def _listed(query):
    """Active before inactive, the primary contact first, then as added."""
    return query.order_by(
        Contact.is_active.desc(), Contact.is_primary.desc(), Contact.id
    )


def contacts_of(db: Session, owner_column, owner_ids) -> dict[int, list[Contact]]:
    """Each owner's contacts in list order, in one query for the page.
    ``owner_column`` is Contact.customer_id or Contact.vendor_id."""
    out: dict[int, list[Contact]] = {}
    ids = list(owner_ids)
    if not ids:
        return out
    for contact in _listed(db.query(Contact).filter(owner_column.in_(ids))):
        out.setdefault(getattr(contact, owner_column.key), []).append(contact)
    return out


# What a phone number is written with besides its digits. The top search
# compares phones on their digits alone, so "5550142" finds "555-0142".
_PHONE_MARKS = (" ", "-", ".", "(", ")", "+")
_PHONE_QUERY = re.compile(r"^[\d\s().+-]+$")
# Fewer digits than this read as part of a number, a year or an amount, not
# as a phone number, and would fill the results with every contact's phone.
PHONE_MIN_DIGITS = 4


def phone_digits(q: str) -> str | None:
    """The digits to look for in a contact's phone or mobile: only when the
    text typed is written as a phone number (digits and the marks above)
    with at least PHONE_MIN_DIGITS digits."""
    text = q.strip()
    if not _PHONE_QUERY.match(text):
        return None
    digits = re.sub(r"\D", "", text)
    return digits if len(digits) >= PHONE_MIN_DIGITS else None


def _digits_of(column):
    """The column with the phone marks taken out, in SQL."""
    from sqlalchemy import func

    for mark in _PHONE_MARKS:
        column = func.replace(column, mark, "")
    return column


def contact_matching(like: str, digits: str | None = None):
    """The condition a contact matches ``like`` (the %pattern%) on: its
    name, the full name as it is shown included, its title or its email,
    and with ``digits`` (see phone_digits) its phone or mobile holding
    those digits, the marks ignored (the top search)."""
    from sqlalchemy import func, or_

    # the name as it is shown, so "Pat Buyer" finds the contact too
    full_name = (
        func.coalesce(Contact.first_name, "")
        + " "
        + func.coalesce(Contact.last_name, "")
    )
    fields = [
        full_name.ilike(like),
        Contact.first_name.ilike(like),
        Contact.last_name.ilike(like),
        Contact.title.ilike(like),
        Contact.email.ilike(like),
    ]
    if digits:
        held = f"%{digits}%"
        fields += [
            _digits_of(Contact.phone).like(held),
            _digits_of(Contact.mobile).like(held),
        ]
    return or_(*fields)


def contact_matches(db: Session, owner_column, like: str):
    """The ids of the owners with a contact whose name, title or email
    matches, for a list's search (``like`` is the %pattern%)."""
    return (
        db.query(owner_column)
        .filter(owner_column.isnot(None), contact_matching(like))
        .scalar_subquery()
    )


def matched_contact_names(
    db: Session, owner_column, owner_ids, like: str, digits: str | None = None
) -> dict:
    """For the top search: each owner's first active contact (in list
    order) whose name, title, email, phone or mobile matches, as the list
    names it, in one query for the results."""
    ids = list(owner_ids)
    if not ids:
        return {}
    out: dict[int, str] = {}
    rows = _listed(
        db.query(Contact).filter(
            owner_column.in_(ids), Contact.is_active, contact_matching(like, digits)
        )
    )
    for contact in rows:
        owner = getattr(contact, owner_column.key)
        if owner not in out:
            out[owner] = contact.display_name or contact.email or contact.phone or ""
    return out


def contact_or_404(db: Session, owner_column, owner_id: int, contact_id: int):
    """The contact, when it is this customer's (or vendor's) own."""
    contact = (
        db.query(Contact)
        .filter(Contact.id == contact_id, owner_column == owner_id)
        .first()
    )
    if contact is None:
        raise HTTPException(status_code=404, detail="Contact not found")
    return contact


def _refuse(sentence: str):
    raise HTTPException(status_code=422, detail=sentence)


def _check_sendable(address: str):
    """A customer's contact is copied on emails, so its address is one the
    sender keeps whole: a single plain address. The sender splits a list
    at each comma or semicolon and drops what is not an address, so
    "pat,buyer@harbor.test" would be copied as "buyer@harbor.test", an
    address nobody entered."""
    from app.services.email_service import MAX_ADDRESS_LENGTH, parse_addresses

    kept, rejected = parse_addresses(address)
    if kept != [address] or rejected or len(address) > MAX_ADDRESS_LENGTH:
        _refuse(
            "That is not an email address a document can be sent to. Enter "
            "one address, such as name@example.com, with no commas, spaces "
            "or accented letters."
        )


def apply_contact(db: Session, contact: Contact, values: dict) -> Contact:
    """Put ``values`` on the contact and check what it then is. The caller
    adds a new contact to the session and commits.

    A contact has a name or a title. One that receives a document has an
    email to receive it at. An inactive contact is nobody's primary
    contact, and marking a contact primary clears the mark on the others
    of the same customer or vendor."""
    for key, value in values.items():
        setattr(contact, key, value)
    if not (contact.first_name or contact.last_name or contact.title):
        _refuse("A contact needs a first name, a last name or a title.")
    if values.get("email"):
        _check_sendable(contact.email)
    if contact.is_active is False:
        contact.is_primary = False
    if any(getattr(contact, flag) for flag in RECEIVES) and not contact.email:
        _refuse(
            "A contact needs an email address to receive documents. Add the "
            "email address, or clear the boxes under Receives."
        )
    if contact.is_primary:
        others = db.query(Contact).filter(Contact.is_primary.is_(True))
        if contact.customer_id is not None:
            others = others.filter(Contact.customer_id == contact.customer_id)
        else:
            others = others.filter(Contact.vendor_id == contact.vendor_id)
        for other in others:
            # one row at a time, so each change reaches the audit log
            if other is not contact:
                other.is_primary = False
    return contact


def _own_email(customer) -> str:
    return (customer.email or "").strip()


def receiving(db: Session, customer, document: str) -> list[str]:
    """The addresses of the customer's active contacts that receive this
    kind of document, in list order, each address once."""
    flag = getattr(Contact, DOCUMENT_FLAGS[document])
    # a purchase order's are the vendor's contacts
    owner = Contact.vendor_id if document == "purchase_order" else Contact.customer_id
    rows = _listed(
        db.query(Contact).filter(
            owner == customer.id,
            Contact.is_active.is_(True),
            flag.is_(True),
        )
    )
    seen, out = set(), []
    for contact in rows:
        address = (contact.email or "").strip()
        if address and address.lower() not in seen:
            seen.add(address.lower())
            out.append(address)
    return out


def send_to(db: Session, customer, document: str) -> str:
    """The To address of a document emailed to this customer: its own
    email, else its first contact that receives the document, else ""."""
    if customer is None:
        return ""
    own = _own_email(customer)
    if own:
        return own
    flagged = receiving(db, customer, document)
    return flagged[0] if flagged else ""


def send_addresses(db: Session, customer, document: str) -> tuple[str, list[str]]:
    """(To, CC) of a document emailed to this customer. The customer's own
    email stays the To address and the contacts that receive the document
    are copied; with no email of its own the first of them is the To
    address. The To address is never also a copy."""
    if customer is None:
        return "", []
    flagged = receiving(db, customer, document)
    to = _own_email(customer) or (flagged[0] if flagged else "")
    return to, [a for a in flagged if a.lower() != to.lower()]


def send_addresses_many(
    db: Session, customers, document: str
) -> dict[int, tuple[str, list[str], bool]]:
    """customer id -> (To, CC, box_off), as send_addresses() says them, read
    for a whole list at once. ``box_off``: there is nobody to write to,
    though an active contact has an email address; its Receives box for this
    kind of document is not ticked."""
    flag = DOCUMENT_FLAGS[document]
    wanted = {c.id: c for c in customers if c is not None}
    ids = list(wanted)
    held: dict[int, list[Contact]] = {}
    for start in range(0, len(ids), 500):
        part = ids[start : start + 500]
        held.update(contacts_of(db, Contact.customer_id, part))
    out = {}
    for cid, customer in wanted.items():
        active = [
            c for c in held.get(cid, []) if c.is_active and (c.email or "").strip()
        ]
        seen, flagged = set(), []
        for contact in active:
            address = contact.email.strip()
            if getattr(contact, flag) and address.lower() not in seen:
                seen.add(address.lower())
                flagged.append(address)
        to = _own_email(customer) or (flagged[0] if flagged else "")
        copies = [a for a in flagged if a.lower() != to.lower()]
        out[cid] = (to, copies, bool(active) and not to)
    return out


def copies_for(db: Session, customer, document: str, data, recipient: str):
    """The CC of a send made from a send window or by an API caller.

    A request that names ``cc`` is taken at its word, an empty one too:
    whoever sends has looked at the list and may have taken a contact off
    it. A request that leaves ``cc`` out gets the contacts that receive
    this kind of document, less the address the email is going to."""
    if "cc" in data.model_fields_set:
        return data.cc
    _to, copies = send_addresses(db, customer, document)
    return [a for a in copies if a.lower() != (recipient or "").lower()] or None


# The names a template a person edits may use for a customer's contacts
# (#1959), beside `customer_name`.
CONTACT_VARIABLES = (
    "contact_name",
    "contact1_name",
    "contact2_name",
    "contact3_name",
)


def _session_of(record):
    """The database session a record was read in; None for a sample or a
    record that is not a row."""
    from sqlalchemy.orm import object_session
    from sqlalchemy.orm.exc import UnmappedInstanceError

    try:
        return object_session(record)
    except UnmappedInstanceError:
        return None


def contact_variables(
    customer,
    document: str | None = None,
    *,
    customer_name: str | None = None,
    addressed_to: str | None = None,
    db: Session | None = None,
) -> dict[str, str]:
    """The contact names a customized email or printed document may use
    (#1959), the same answer wherever one is rendered.

    ``contact_name`` is the person this document is addressed to, never
    blank: the contact picked on the document itself (its "Attn:",
    ``addressed_to``, the name as it was when picked), else the customer's
    first contact that receives this kind of document (``document`` is a
    DOCUMENT_FLAGS key), else the customer's first contact, else the
    customer's name (``customer_name`` when the caller names the customer
    another way).

    ``contact1_name`` to ``contact3_name`` are the customer's contacts in
    the order its page lists them, each "" when there is none.

    Only active contacts count: an inactive one is kept for the record and
    never written to. These are a customer's contacts; a vendor's
    documents do not get the names."""
    if customer_name is None:
        customer_name = getattr(customer, "name", None) or ""
    contacts: list[Contact] = []
    customer_id = getattr(customer, "id", None)
    if customer_id is not None:
        db = db if db is not None else _session_of(customer)
        if db is not None:
            contacts = [
                c
                for c in _listed(
                    db.query(Contact).filter(
                        Contact.customer_id == customer_id,
                        Contact.is_active.is_(True),
                    )
                )
                if c.display_name
            ]
    names = [c.display_name for c in contacts]
    flag = DOCUMENT_FLAGS.get(document or "")
    receives = [c.display_name for c in contacts if flag and getattr(c, flag)]
    out = {
        "contact_name": (
            (addressed_to or "").strip()
            or (receives[0] if receives else "")
            or (names[0] if names else "")
            or customer_name
        )
    }
    for n, key in enumerate(CONTACT_VARIABLES[1:]):
        out[key] = names[n] if n < len(names) else ""
    return out


# The names for a sample render (a test email, a reminder's wording check):
# a customer with two contacts, the first of them addressed.
SAMPLE_CONTACT_VARIABLES = {
    "contact_name": "Pat Sample",
    "contact1_name": "Pat Sample",
    "contact2_name": "Lee Sample",
    "contact3_name": "",
}
