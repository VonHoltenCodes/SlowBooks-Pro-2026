# ============================================================================
# Hide donor identity (#1969)
#
# A per-token box, and the same box on a Read-only user: the reader works the
# books without learning who gave. Everything is decided here and applied by
# the gate (app.main), in four parts:
#
#   1. Refused routes. Donor and customer records, the donor-level reports
#      and documents, and the places that hold names this module cannot
#      number (attachments, the audit log, bank rules, backups and whole-file
#      exports) answer 403 with REFUSAL. REFUSED is the list.
#   2. Numbered answers. Every other answer is read before it is sent: each
#      known name, address, email and phone of a customer is replaced by
#      "Donor <the customer's id>", wherever it stands (a structured field,
#      or text the ledger saved such as "Payment from <name>"), in JSON, CSV
#      and HTML. A name the customer had before a rename is known from the
#      audit log. A PDF or a print page is numbered twice: what the page is
#      drawn from is numbered and blanked by field before the page is made
#      (context_for_page, called for every template pdf_service renders:
#      an address field is empty there as it is in JSON, and a name is
#      numbered before a column can cut it short or set a long word of it
#      apart), and the page itself is then read like any other text
#      (page_for_pdf). A report that cuts its own text to a column's width
#      numbers what it reads first (shown). Any other file is refused
#      unless BINARY_OK names it.
#   3. Searches. A search that could match a donor's name is answered as a
#      search that found nothing: the text is swapped for one that matches
#      nothing before the route sees it (query_without_names).
#   4. Backups. A token may not have this box and Can make backups: a backup
#      is the whole company file.
#
# What this cannot do is said in docs/server-edition.md: a name typed into a
# memo in other words than the donor's record has is not recognized.
#
# The number is the customer's own id: stable, and nothing about the name
# can be worked back from it. Every customer is numbered alike, whatever
# the company type calls them.
# ============================================================================

import contextvars
import datetime
import enum
import functools
import html
import json
import numbers
import re
import types
from urllib.parse import parse_qsl, quote, urlencode

from starlette.responses import JSONResponse, Response

# The request's privacy state, or None when the reader is shown names: set by
# the gate, read by pdf_service and by any route that asks hidden().
_state: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "donor_privacy_state", default=None
)

REFUSAL = (
    "Donor identity is hidden for this sign-in or token, so donor and "
    "customer records and the reports and documents about one donor are not "
    "available to it."
)
FILE_REFUSAL = (
    "Donor identity is hidden for this sign-in or token, so a file that "
    "cannot be read for names is not available to it."
)
BACKUPS_REFUSAL = (
    "A token cannot both hide donor identity and make backups: a backup is "
    "the whole company file, with every donor's name in it. Choose one. "
    "Nothing was changed."
)
READONLY_ONLY = (
    "Hide donor identity is for a Read-only user. Choose the Read-only role, "
    "or leave the box unticked. Nothing was changed."
)

# What stands in place of a name: "Donor 1042".
WORD = "Donor"
# A name on the books that is not a customer's (a fund's Donor / grantor box)
UNNUMBERED = "Donor (name hidden)"


def number(customer_id) -> str:
    return f"{WORD} {customer_id}"


# ---- 1. refused routes ------------------------------------------------------

# Path patterns, every method. Matched against the path the router matches.
REFUSED = tuple(
    re.compile(p)
    for p in (
        # the records themselves, their contacts, past donors, labels
        r"^/api/customers(/|$)",
        # giving statements and acknowledgment letters
        r"^/api/donors(/|$)",
        # the donor-level reports: contributions by donor, one customer's
        # statement, pledges by donor
        r"^/api/reports/(income-by-customer|customer-statement|pledges)(/|$)",
        # who is sent statements and reminders, and the letters themselves
        r"^/api/automatic-emails(/|$)",
        r"^/api/collections(/|$)",
        r"^/api/email-log(/|$)",
        # a customer's resale permit is an identity paper
        r"^/api/reseller-permits(/|$)",
        # before and after values of every record, donors included
        r"^/api/audit(/|$)",
        r"^/api/activity(/|$)",
        # a file's name and its contents are whatever someone scanned
        r"^/api/attachments(/|$)",
        r"^/api/ocr(/|$)",
        # a rule's text is often a donor's name as the bank writes it
        r"^/api/bank-rules(/|$)",
        # the whole company file, or the customer list whole
        r"^/api/backups(/|$)",
        r"^/api/company-file(/|$)",
        r"^/api/accountants-copy(/|$)",
        r"^/api/reports/accountants-package(/|$)",
        r"^/api/(csv|iif)/export/(customers|all)(/|$)",
        r"^/api/(csv|iif)/import(/|$)",
        r"^/api/migration(/|$)",
        # the in-app AI questions read the books by name
        r"^/api/analytics/ai-",
        # a payment page and a Stripe invoice are addressed to the donor
        r"^/api/stripe-invoicing/invoices(/|$)",
        r"^/api/payments/payment-link(/|$)",
        # a document sent by mail is drawn in the request that sends it, so
        # what would go out is the numbered one: the donor's own invoice
        # addressed to "Donor 4", a vendor's purchase order with no place
        # to ship to. A reader who is not shown who it is to does not send.
        r"^/api/(invoices|estimates|purchase-orders)/[^/]+/email(-preview)?$",
        r"^/api/reports/batch-email-statements$",
    )
)

# Files that are not text and hold no donor: the company's own logo and icons.
BINARY_OK = tuple(
    re.compile(p)
    for p in (
        r"^/api/uploads/(logo|app-icons)(/|$)",
        r"^/api/auth/",
    )
)


def refused(path: str) -> bool:
    return any(p.match(path) for p in REFUSED)


def refusal_response() -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": REFUSAL})


# ---- the request's state ----------------------------------------------------


def begin(on: bool) -> None:
    """Called by the gate for every request: the state for a reader names
    are hidden from, None for everyone else."""
    _state.set({"masker": None, "pdf": False} if on else None)


def hidden() -> bool:
    return _state.get() is not None


def user_hides(session: dict) -> bool:
    """The signed-in user's row has the box ticked. The gate asks only for a
    Read-only sign-in; on any other role the box gives nothing."""
    import app.database as database
    from app.models.users import ROLE_READONLY, User
    from app.services.auth import SESSION_USER_ID_KEY

    user_id = session.get(SESSION_USER_ID_KEY)
    if not user_id:
        return False
    db = database.SessionLocal()
    try:
        user = db.get(User, user_id)
        return bool(
            user is not None and user.role == ROLE_READONLY and user.hide_donor_identity
        )
    finally:
        db.close()


# ---- 2. the names, and the text without them --------------------------------

# A customer's columns that say who they are. A name of two letters is still
# a name; the others (a phone, a street) count from four characters, so a
# stray "1" is not numbered wherever it stands.
_NAME_COLUMNS = ("name", "company")
_OTHER_COLUMNS = (
    "email",
    "phone",
    "mobile",
    "fax",
    "website",
    "bill_address1",
    "bill_address2",
    "ship_address1",
    "ship_address2",
    "tax_id",
    "stripe_customer_id",
)
_CONTACT_COLUMNS = ("email", "phone", "mobile")
_MIN_NAME = 2
_MIN_OTHER = 4

# Fields that carry a donor's name under their own key: numbered by the
# row's customer_id when it has one, whatever the text says (a name from
# before the audit log kept renames is numbered too).
NAME_KEYS = frozenset(
    {
        "customer_name",
        "customer_display_name",
        "customer_full_name",
        "customer_company",
        "donor_name",
        "donor",
        "received_from",
        "received_from_name",
        "bill_to_name",
        "ship_to_name",
        "parent_customer_name",
        "parent_name",
        "tenant_name",
    }
)
# Fields that say where a donor lives or how to reach them: emptied.
BLANK_KEYS = frozenset(
    {
        "customer_email",
        "customer_phone",
        "customer_address",
        "customer_notes",
        "bill_to",
        "ship_to",
        "bill_address1",
        "bill_address2",
        "bill_city",
        "bill_state",
        "bill_zip",
        "bill_country",
        "ship_address1",
        "ship_address2",
        "ship_city",
        "ship_state",
        "ship_zip",
        "ship_country",
        "billing_address",
        "shipping_address",
        "bill_to_address",
        "ship_to_address",
        "salutation",
        "email_to",
        "sent_to",
    }
)


# On a printed page only: the country frozen on a document beside its street.
_PAGE_BLANK_KEYS = BLANK_KEYS | {"bill_to_country", "ship_to_country"}
# The person a document is addressed to at the donor ("Attn: ..."): empty on
# a page whose document is a customer's. A purchase order's is the vendor's.
_PAGE_CONTACT_KEYS = frozenset(
    {"attn", "contact_name", "contact1_name", "contact2_name", "contact3_name"}
)
# What a page is drawn from that is not the books' text: left as it is.
_PAGE_OWN_KEYS = frozenset({"company", "terms", "company_logo_data_uri"})
# Values with no text of the books in them, and sets and functions, which a
# page reads as they are.
_PLAIN = (
    bool,
    numbers.Number,
    datetime.date,
    datetime.time,
    datetime.timedelta,
    bytes,
    enum.Enum,
    type,
    types.ModuleType,
    types.FunctionType,
    types.BuiltinFunctionType,
    types.MethodType,
    functools.partial,
    set,
    frozenset,
)


def _norm(text: str) -> str:
    return " ".join(str(text).split()).casefold()


def _clean(value) -> str:
    return " ".join(str(value).split()) if isinstance(value, str) else ""


def _harvest(db) -> tuple[dict, set]:
    """({normalized value: what stands in its place}, every value a search
    may not touch), from the customers, their contacts, every earlier value
    the audit log kept, and each fund's Donor / grantor box."""
    from app.models.audit import AuditLog
    from app.models.classes import TxnClass
    from app.models.contacts import Contact, Customer

    found: dict[str, int | None] = {}
    search_only: set[str] = set()

    def take(value, customer_id, least):
        text = _clean(value)
        if len(text) < least:
            return
        key = _norm(text)
        known = found.get(key, -1)
        if known == -1:
            found[key] = customer_id
        elif customer_id is not None and (known is None or customer_id < known):
            # two donors with one name or one address: the lower number
            found[key] = customer_id

    def take_customer(values: dict, customer_id):
        for column in _NAME_COLUMNS:
            take(values.get(column), customer_id, _MIN_NAME)
        for column in _OTHER_COLUMNS:
            take(values.get(column), customer_id, _MIN_OTHER)

    def take_contact(values: dict):
        customer_id = values.get("customer_id")
        if not customer_id:
            return
        first, last = _clean(values.get("first_name")), _clean(values.get("last_name"))
        if first and last:
            take(f"{first} {last}", customer_id, _MIN_NAME)
            take(f"{last}, {first}", customer_id, _MIN_NAME)
        elif first or last:
            take(first or last, customer_id, _MIN_OTHER)
        for part in (first, last):
            if len(part) >= _MIN_NAME:
                search_only.add(_norm(part))
        for column in _CONTACT_COLUMNS:
            take(values.get(column), customer_id, _MIN_OTHER)

    customer_columns = _NAME_COLUMNS + _OTHER_COLUMNS
    for row in db.query(
        Customer.id, *[getattr(Customer, c) for c in customer_columns]
    ).all():
        take_customer(dict(zip(customer_columns, row[1:])), row[0])
    for row in db.query(
        Contact.customer_id,
        Contact.first_name,
        Contact.last_name,
        Contact.email,
        Contact.phone,
        Contact.mobile,
    ).filter(Contact.customer_id.isnot(None)):
        take_contact(
            dict(
                zip(
                    ("customer_id", "first_name", "last_name") + _CONTACT_COLUMNS,
                    row,
                )
            )
        )
    # what a record said before it was changed or deleted (columns only, so
    # the log's own reader rules have no row to load)
    for table, record_id, old, new in db.query(
        AuditLog.table_name,
        AuditLog.record_id,
        AuditLog.old_values,
        AuditLog.new_values,
    ).filter(AuditLog.table_name.in_(("customers", "contacts"))):
        for values in (old, new):
            if not isinstance(values, dict):
                continue
            if table == "customers":
                take_customer(values, record_id)
            else:
                take_contact(values)
    for (typed,) in db.query(TxnClass.donor_name).filter(
        TxnClass.donor_name.isnot(None)
    ):
        take(typed, None, _MIN_NAME)
    replacements = {
        key: (number(cid) if cid is not None else UNNUMBERED)
        for key, cid in found.items()
    }
    return replacements, set(replacements) | search_only


_EDGE_BEFORE = r"(?<![^\W_])"
_EDGE_AFTER = r"(?![^\W_])"
_WORD = re.compile(r"[^\W_]+")


class _Finder:
    """Finds any of many values in a text, by the first word of each: one
    pass over the text's words and a dictionary lookup per word, so a long
    donor list costs no more per answer than a short one. A value is found
    whole, at a word's edges, in any letter case, with white space between
    its words or what a file's name or an address writes for a space."""

    _BETWEEN = r"(?:\s|_|-|\+|%20)+"

    def __init__(self, values):
        self._by_first: dict[str, list] = {}
        self._made: dict[str, re.Pattern] = {}
        for value in values:
            first = _WORD.search(value)
            if first is not None:
                self._by_first.setdefault(first.group(0), []).append(
                    (first.start(), value)
                )
        for found in self._by_first.values():
            found.sort(key=lambda item: len(item[1]), reverse=True)

    def _pattern(self, value: str):
        made = self._made.get(value)
        if made is None:
            made = self._made[value] = re.compile(
                _EDGE_BEFORE
                + self._BETWEEN.join(re.escape(word) for word in value.split())
                + _EDGE_AFTER,
                re.IGNORECASE,
            )
        return made

    def sub(self, text: str, put) -> str:
        out, done = [], 0
        for word in _WORD.finditer(text):
            if word.start() < done:
                continue
            for lead, value in self._by_first.get(word.group(0).casefold(), ()):
                start = word.start() - lead
                if start < done:
                    continue
                hit = self._pattern(value).match(text, start)
                if hit:
                    out.append(text[done:start])
                    out.append(put(value))
                    done = hit.end()
                    break
        if not out:
            return text
        out.append(text[done:])
        return "".join(out)


class Masker:
    """The names of one company's donors, and text without them."""

    def __init__(self, db):
        self.replacements, search_values = _harvest(db)
        self.names = NameIndex(search_values)
        # the same values as a page, a CSV cell or an address writes them
        written = dict(self.replacements)
        for key, put in self.replacements.items():
            for other in (
                html.escape(key),
                html.escape(key, quote=False),
                # as the printed pages' templates write a quote mark
                html.escape(key).replace("&#x27;", "&#39;").replace("&quot;", "&#34;"),
                key.replace('"', '""'),
                quote(key, safe=""),
                quote(key, safe="").casefold(),
            ):
                written.setdefault(_norm(other), put)
        self._written = written
        self._text = _Finder(written)

    def text(self, value: str) -> str:
        if not value:
            return value
        return self._text.sub(value, lambda found: self._written.get(found, WORD))

    def file_name(self, value: str) -> str:
        if not value:
            return value
        return self._text.sub(
            value, lambda found: self._written.get(found, WORD).replace(" ", "-")
        )

    def json(self, value):
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, list):
            return [self.json(item) for item in value]
        if isinstance(value, tuple):
            # not in an answer read back from JSON: in a report's rows
            # before they are written (shown)
            return tuple(self.json(item) for item in value)
        if isinstance(value, dict):
            return self._dict(value, self.json, BLANK_KEYS)
        return value

    def _dict(self, value: dict, inner, blank, contact=frozenset(), keys=True) -> dict:
        customer_id = value.get("customer_id")
        if not isinstance(customer_id, int) or isinstance(customer_id, bool):
            customer_id = None
        out = {}
        for key, item in value.items():
            shown = self.text(key) if keys and isinstance(key, str) else key
            if key in NAME_KEYS and isinstance(item, str) and item.strip():
                if customer_id is not None:
                    item = number(customer_id)
                else:
                    numbered = self.text(item)
                    item = numbered if numbered != item else WORD
            elif key in blank and isinstance(item, (str, dict, list)):
                item = "" if isinstance(item, str) else type(item)()
            elif key in contact and customer_id is not None and isinstance(item, str):
                item = ""
            elif key == "customer" and isinstance(item, dict):
                item = self._customer(item)
            else:
                item = inner(item)
            out[shown] = item
        return out

    # ---- what a printed page is drawn from ----

    def page(self, value):
        """A value a page's template is given, for a reader names are hidden
        from: text numbered, a dict as JSON's is, a record (an invoice, its
        lines, its customer) behind a stand-in that numbers and blanks its
        fields as they are read."""
        if value is None or isinstance(value, _PLAIN) or isinstance(value, _Record):
            return value
        if isinstance(value, str):
            out = self.text(value)
            if out is not value and hasattr(value, "__html__"):
                # text a template prints as written (an escaped letter's
                # body): the names in it are written as a page writes them
                out = type(value)(out)
            return out
        if isinstance(value, dict):
            made = self._dict(value, self.page, _PAGE_BLANK_KEYS, _PAGE_CONTACT_KEYS)
            if type(value) is dict:
                return made
            try:
                # a dict of another kind (one with a default) stays one
                kept = value.copy()
                kept.clear()
                kept.update(made)
                return kept
            except Exception:
                return made
        if isinstance(value, list):
            return [self.page(item) for item in value]
        if isinstance(value, tuple):
            items = [self.page(item) for item in value]
            make = getattr(type(value), "_make", None)
            return make(items) if make else tuple(items)
        if hasattr(value, "__next__") or type(value).__module__.startswith("jinja2"):
            return value
        return _Record(value, self, _kind_of(value))

    def _field(self, owner, kind, name: str, value):
        """One field of a record, as the page is given it."""
        if name.startswith("_") or value is None:
            return value
        if isinstance(value, (types.MethodType, types.FunctionType, functools.partial)):

            def answer(*args, **kwargs):
                return self._field(owner, kind, name, value(*args, **kwargs))

            return answer
        if isinstance(value, _PLAIN):
            return value
        if kind is not None:
            # a donor's own record, or a person at the donor: the number in
            # place of the name and nothing else in words
            if isinstance(value, str):
                if kind == "customer" and name in ("name", "display_name"):
                    return number(getattr(owner, "id", None))
                return ""
            if isinstance(value, (list, tuple, dict)):
                return type(value)() if type(value) in (list, tuple, dict) else []
            return self.page(value) if _kind_of(value) else None
        customer_id = getattr(owner, "customer_id", None)
        if not isinstance(customer_id, int) or isinstance(customer_id, bool):
            customer_id = None
        if isinstance(value, str):
            if name in NAME_KEYS and value.strip():
                if customer_id is not None:
                    return number(customer_id)
                numbered = self.text(value)
                return numbered if numbered != value else WORD
            if name in _PAGE_BLANK_KEYS:
                return ""
            if name in _PAGE_CONTACT_KEYS and customer_id is not None:
                return ""
        elif name in _PAGE_BLANK_KEYS and isinstance(value, (dict, list, tuple)):
            return type(value)() if type(value) in (list, tuple, dict) else []
        return self.page(value)

    def context(self, context: dict) -> dict:
        """Everything a template is given, by name."""
        ids = set()
        for value in context.values():
            if value is None or isinstance(value, (_PLAIN, str, dict, list, tuple)):
                continue
            customer_id = getattr(value, "customer_id", None)
            if isinstance(customer_id, int) and not isinstance(customer_id, bool):
                ids.add(customer_id)
        known = dict(context)
        if len(ids) == 1 and "customer_id" not in known:
            # the one document the page is of says whose it is
            known["customer_id"] = ids.pop()
        own = {k: known.pop(k) for k in _PAGE_OWN_KEYS if k in known}
        # a template's own names for what it is given are never text
        out = self._dict(
            known, self.page, _PAGE_BLANK_KEYS, _PAGE_CONTACT_KEYS, keys=False
        )
        if "customer_id" not in context:
            out.pop("customer_id", None)
        out.update(own)
        return out

    def _customer(self, row: dict) -> dict:
        """A customer written into another record: its number and nothing
        else about it."""
        customer_id = row.get("id")
        if isinstance(customer_id, int) and not isinstance(customer_id, bool):
            return {"id": customer_id, "name": number(customer_id)}
        return {"name": WORD}

    # ---- 3. searches ----

    def touches_a_name(self, term: str) -> bool:
        return self.names.touches(term)


def _kind_of(value):
    """ "customer" for a donor's record, "contact" for a person at a donor,
    None for anything else."""
    from app.models.contacts import Contact, Customer

    if isinstance(value, Customer):
        return "customer"
    if isinstance(value, Contact) and getattr(value, "customer_id", None):
        return "contact"
    return None


class _Record:
    """A record a page is drawn from (an invoice, a line, a customer), read
    through the masker: each field is numbered or blanked as it is read, and
    the record itself is never changed."""

    __slots__ = ("_sb_of", "_sb_masker", "_sb_kind")

    def __init__(self, record, masker, kind):
        object.__setattr__(self, "_sb_of", record)
        object.__setattr__(self, "_sb_masker", masker)
        object.__setattr__(self, "_sb_kind", kind)

    def __getattr__(self, name):
        record = self._sb_of
        return self._sb_masker._field(
            record, self._sb_kind, name, getattr(record, name)
        )

    def __setattr__(self, name, value):
        raise AttributeError("a record a page is drawn from is only read")

    def __getitem__(self, key):
        record = self._sb_of
        name = key if isinstance(key, str) else ""
        return self._sb_masker._field(record, self._sb_kind, name, record[key])

    def __iter__(self):
        for item in self._sb_of:
            yield self._sb_masker._field(self._sb_of, self._sb_kind, "", item)

    def __call__(self, *args, **kwargs):
        return self._sb_masker._field(
            self._sb_of, self._sb_kind, "", self._sb_of(*args, **kwargs)
        )

    def __len__(self):
        return len(self._sb_of)

    def __bool__(self):
        return bool(self._sb_of)

    def __contains__(self, item):
        return _bare(item) in self._sb_of

    def __eq__(self, other):
        return self._sb_of == _bare(other)

    def __ne__(self, other):
        return self._sb_of != _bare(other)

    def __lt__(self, other):
        return self._sb_of < _bare(other)

    def __hash__(self):
        return hash(self._sb_of)

    def __str__(self):
        if self._sb_kind == "customer":
            return number(getattr(self._sb_of, "id", None))
        if self._sb_kind:
            return ""
        return self._sb_masker.text(str(self._sb_of))

    def __repr__(self):
        return f"<a record read without names: {type(self._sb_of).__name__}>"


def _bare(value):
    return value._sb_of if isinstance(value, _Record) else value


class NameIndex:
    """Every value a search may not touch, kept so one question is a few
    scans of one long string however many donors there are."""

    # a search longer than this is not weighed: it is answered as no match
    LONGEST = 200

    def __init__(self, values):
        self.values = {v for v in (_norm(v) for v in values) if v}
        self._all = "\n" + "\n".join(sorted(self.values)) + "\n"
        digits = (re.sub(r"\D", "", v) for v in self.values)
        self._digits = "\n".join(d for d in digits if len(d) >= 7)

    def touches(self, term: str) -> bool:
        """The text could match a donor's name, or the part of saved text
        that is one: it is inside a name, holds one, or its end is the start
        of one (or its start the end of one) at a word's edge. Matching the
        first letters of a name after "Payment from " is matching the name."""
        v = _norm(term)
        if not v or not self.values:
            return False
        if not any(ch.isalpha() for ch in v):
            # a phone number, typed in full or nearly
            digits = re.sub(r"\D", "", v)
            return len(digits) >= 7 and digits in self._digits
        if len(v) > self.LONGEST or "\n" in v:
            return True
        if v in self._all:
            return True
        size = len(v)
        for start in range(size):
            for end in range(start + 1, size + 1):
                if v[start:end] in self.values:
                    return True
        for k in range(1, size):
            # the last k letters begin a name, and begin a word in the search
            if not v[-k - 1].isalnum() and ("\n" + v[-k:]) in self._all:
                return True
            # the first k letters end a name, and end a word in the search
            if not v[k].isalnum() and (v[:k] + "\n") in self._all:
                return True
        return False


# The names are read once and kept until the books change: making the
# pattern for a long donor list on every request would slow each answer.
# One entry per database, known by a stamp of the rows the names come from.
_kept: dict = {}
_KEPT_AT_MOST = 8


def _stamp(db) -> tuple:
    from sqlalchemy import func

    from app.models.audit import AuditLog
    from app.models.classes import TxnClass
    from app.models.contacts import Contact, Customer

    return (
        tuple(
            db.query(
                func.count(Customer.id),
                func.max(Customer.id),
                func.max(Customer.updated_at),
                func.sum(func.length(Customer.name)),
            ).one()
        ),
        tuple(db.query(func.count(Contact.id), func.max(Contact.id)).one()),
        tuple(
            db.query(func.count(AuditLog.id), func.max(AuditLog.id))
            .filter(AuditLog.table_name.in_(("customers", "contacts", "classes")))
            .one()
        ),
        tuple(
            db.query(
                func.count(TxnClass.donor_name),
                func.sum(func.length(TxnClass.donor_name)),
            ).one()
        ),
    )


def masker() -> Masker | None:
    """The request's masker, made once; None when names are shown."""
    state = _state.get()
    if state is None:
        return None
    if state["masker"] is None:
        import app.database as database

        db = database.SessionLocal()
        try:
            bind = db.get_bind()
            where = str(getattr(bind, "engine", bind).url)
            stamp = _stamp(db)
            kept = _kept.get(where)
            if kept is None or kept[0] != stamp:
                if len(_kept) >= _KEPT_AT_MOST:
                    _kept.clear()
                kept = _kept[where] = (stamp, Masker(db))
            state["masker"] = kept[1]
        finally:
            db.close()
    return state["masker"]


def page_for_pdf(page: str) -> str:
    """The page a PDF is drawn from, without the names (pdf_service calls
    this for every PDF). Unchanged for a reader who is shown names."""
    state = _state.get()
    if state is None:
        return page
    state["pdf"] = True
    return masker().text(page)


def context_for_page(context: dict) -> dict:
    """What a printed page's template is given (pdf_service calls this for
    every page it renders), for a reader names are hidden from: each donor
    numbered and each address field empty in the values themselves, before
    the template cuts, wraps or joins them. The same dict for a reader who
    is shown names."""
    if _state.get() is None:
        return context
    return masker().context(context)


def shown(value):
    """A report's figures as the reader is given them in JSON, for a report
    that cuts its text to fit a column before the page is made: a name is
    numbered whole first. The same value for a reader who is shown names."""
    if _state.get() is None:
        return value
    return masker().json(value)


# Query parameters that take one of a fixed set of words, a date, a number
# or a list of ids: never compared with a name, so left as sent. Any other
# parameter is text a route may search with.
FIXED_PARAMS = frozenset(
    {
        "basis",
        "status",
        "compare",
        "columns",
        "show",
        "period",
        "job_type",
        "month",
        "week_ending",
        "section",
        "log_status",
        "job_ids",
        "class_ids",
        "layout",
        "kind",
        "ids",
        "direction",
        "customer_type",
        "active",
        "date_to",
        "date_from",
        "start_date",
        "end_date",
        "as_of_date",
        "as_of",
        "item_id",
        "basis_wording",
        "accountant_report",
        "version",
        "type",
        "to_currency",
        "from_currency",
        "source_type",
        "report_type",
        "provider",
        "item_type",
        "format",
        "field",
        "expanded",
        "entity_type",
        "doc_type",
        "doc_key",
        "detail_type",
        "days",
        "customer_ids",
        "action",
        "account_type",
        "state",
    }
)
# An order by name says whose name comes first: answered in the list's own
# order instead.
ORDER_PARAMS = frozenset({"sort", "sort_by", "order_by", "order"})
_ORDER_BY_NAME = re.compile(r"customer|donor|name|received|payee|tenant", re.I)


# A letter no book holds (a private-use character): text made of it matches
# nothing, and is as long as the text it stands in for, so a route that
# checks a search's length answers as it would have.
_NO_MATCH = "\ue83a"


def query_without_names(query_string: bytes) -> bytes:
    """The request's query with any text that could match a donor's name
    swapped for text that matches nothing, so the route answers as a search
    that found nothing. A search by a document number, an amount or a memo
    word is left as it was sent."""
    if not query_string:
        return query_string
    pairs = parse_qsl(query_string.decode("ascii", "replace"), keep_blank_values=True)
    names = masker()
    changed = False
    out = []
    for key, value in pairs:
        swap = False
        if key in ORDER_PARAMS:
            swap = bool(_ORDER_BY_NAME.search(value))
        elif key not in FIXED_PARAMS and value:
            swap = names.touches_a_name(value)
        if swap:
            value = _NO_MATCH * len(value)
            changed = True
        out.append((key, value))
    if not changed:
        return query_string
    return urlencode(out).encode("ascii")


# ---- the answer, read before it is sent -------------------------------------

_TEXT_TYPES = ("text/", "application/json", "application/xml", "application/x-iif")


def prepare(scope) -> None:
    """Before the route runs: no gzip (the answer is read as text here), and
    no search by a name."""
    scope["headers"] = [
        (k, v) for k, v in scope.get("headers", []) if k.lower() != b"accept-encoding"
    ]
    masker()
    scope["query_string"] = query_without_names(scope.get("query_string", b""))


_WRITE_METHODS = ("POST", "PUT", "PATCH")
_UNSEEN_KEYS = NAME_KEYS | BLANK_KEYS


def _without_unseen(value):
    if isinstance(value, dict):
        return {
            key: _without_unseen(item)
            for key, item in value.items()
            if key not in _UNSEEN_KEYS
        }
    if isinstance(value, list):
        return [_without_unseen(item) for item in value]
    return value


async def body_without_unseen(request) -> None:
    """A reader who is sent an invoice with its address fields blank may
    send them back as it got them: the fields it is never shown are taken
    out of what it sends, so a save leaves them as they are in the books."""
    if request.method not in _WRITE_METHODS:
        return
    if "json" not in (request.headers.get("content-type") or "").lower():
        return
    body = await request.body()
    if not body:
        return
    try:
        sent = json.loads(body)
    except ValueError:
        return
    kept = _without_unseen(sent)
    if kept == sent:
        return
    body = json.dumps(kept).encode("utf-8")
    # the request's own cache of its body is what the route is handed
    request._body = body
    request.scope["headers"] = [
        (k, v) if k.lower() != b"content-length" else (k, str(len(body)).encode())
        for k, v in request.scope["headers"]
    ]


async def numbered(response, path: str):
    """The route's answer with every donor's name numbered, or a refusal for
    a file that cannot be read for names."""
    chunks = []
    iterator = getattr(response, "body_iterator", None)
    if iterator is not None:
        async for chunk in iterator:
            chunks.append(chunk if isinstance(chunk, bytes) else chunk.encode("utf-8"))
        body = b"".join(chunks)
    else:
        body = getattr(response, "body", b"") or b""
    state = _state.get() or {}
    names = masker()
    content_type = (response.headers.get("content-type") or "").lower()
    kind = content_type.split(";")[0].strip()
    if not body:
        out = body
    elif kind.endswith("json"):
        try:
            data = json.loads(body)
        except ValueError:
            return JSONResponse(status_code=403, content={"detail": FILE_REFUSAL})
        out = json.dumps(names.json(data), ensure_ascii=False).encode("utf-8")
    elif kind.startswith(_TEXT_TYPES):
        charset = "utf-8"
        found = re.search(r"charset=([\w-]+)", content_type)
        if found:
            charset = found.group(1)
        try:
            out = names.text(body.decode(charset)).encode(charset)
        except (LookupError, UnicodeError):
            return JSONResponse(status_code=403, content={"detail": FILE_REFUSAL})
    elif kind == "application/pdf" and state.get("pdf"):
        # drawn from a page page_for_pdf has already numbered
        out = body
    elif any(p.match(path) for p in BINARY_OK):
        out = body
    else:
        return JSONResponse(status_code=403, content={"detail": FILE_REFUSAL})
    sent = Response(content=out, status_code=response.status_code)
    kept = []
    for key, value in response.raw_headers:
        lower = key.lower()
        if lower in (b"content-length", b"content-encoding"):
            continue
        if lower == b"content-disposition":
            value = names.file_name(value.decode("latin-1")).encode(
                "latin-1", "replace"
            )
        kept.append((key, value))
    kept.append((b"content-length", str(len(out)).encode("ascii")))
    sent.raw_headers = kept
    sent.background = getattr(response, "background", None)
    return sent
