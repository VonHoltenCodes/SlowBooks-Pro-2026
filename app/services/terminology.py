"""Terminology — the words a company sees, decided by Settings -> company_type.

A nonprofit never sells anything, so "Customer", "Invoice", "Sales Receipt"
and "Profit & Loss" are wrong on every screen and every printed page.
Instead of a second set of pages, one dictionary swaps the visible words
at render time: Customer -> Donor, Invoice -> Pledge, Class -> Fund, Profit
& Loss -> Statement of Activities. Nothing in the API, the database or the
export formats changes name; a business company sees no difference.

This is the server twin of ``app/static/js/terms.js`` — the two
dictionaries must agree (``tests/test_terminology.py`` checks). Keys are
ALWAYS the business words. Bare "Sales", "Vendor", "Bill", "Estimate" and
"Payment" are deliberately not keys: phrases carry the swap, so "Sales Tax"
can never become "Contributions Tax".
"""

from __future__ import annotations

import re
import string

NONPROFIT: dict[str, str] = {
    # people
    "Customer": "Donor",
    "Customers": "Donors",
    "Customer Center": "Donor Center",
    "New Customer": "New Donor",
    "Active Customers": "Active Donors",
    "Customer Statement": "Donor Statement",
    "Customers & Sales": "Donors & Contributions",
    "Income by Customer": "Contributions by Donor",
    # documents
    "Invoice": "Pledge",
    "Invoices": "Pledges",
    "Create Invoice": "Create Pledge",
    "Create Invoices": "Create Pledges",
    "New Invoice": "New Pledge",
    "Recurring Invoices": "Recurring Pledges",
    # the receivables cards hold pledges and program-fee invoices both, and
    # their titles say so (#969)
    "Overdue Invoices": "Overdue Pledges & Invoices",
    "The oldest overdue invoices": "The oldest overdue pledges and invoices",
    "Recent Invoices": "Recent Pledges & Invoices",
    "The last five invoices": "The last five pledges and invoices",
    "Total Invoiced": "Total Pledged",
    # Income by Customer's count column: every sales document in the row,
    # so a nonprofit's names all three kinds it counts
    "Invoices & Receipts": "Pledges, Invoices & Donations",
    "Sales Receipt": "Donation",
    "Sales Receipts": "Donations",
    "Enter Sales Receipts": "Enter Donations",
    # ledger
    "Income": "Revenue & Support",
    "Total Income": "Total Revenue & Support",
    "Other Income": "Other Revenue & Support",
    "Total Other Income": "Total Other Revenue & Support",
    "Net Other Income": "Net Other Revenue & Support",
    "Net Operating Income": "Change in Net Assets from Operations",
    "Net Income": "Change in Net Assets",
    "Equity": "Net Assets",
    "Total Equity": "Total Net Assets",
    "Liabilities + Equity": "Liabilities + Net Assets",
    "Profit & Loss": "Statement of Activities",
    "P&L": "Activities",
    "P&L by Class": "Activities by Fund",
    "P&L: This Month vs Last": "Activities: This Month vs Last",
    "P&L: This Period vs Last": "Activities: This Period vs Last",
    "P&L: Year to Date": "Activities: Year to Date",
    "Balance Sheet": "Statement of Financial Position",
    "Balance Sheet Trend": "Statement of Financial Position Trend",
    "Statement of Changes in Equity": "Statement of Changes in Net Assets",
    "Class": "Fund",
    "Classes": "Funds",
    # grants
    "Job": "Grant",
    "Jobs": "Grants",
    "Job Costs": "Grant Costs",
    "Job Cost Entries": "Grant Cost Entries",
    "Job Cost Entry": "Grant Cost Entry",
    "Job Budget vs Actual": "Grant Budget vs Actual",
    "Jobs: Budget vs Actual": "Grants: Budget vs Actual",
    "Job Profitability": "Grant Income & Costs",
    # a grant's billing schedule holds its grant agreement, not a purchase
    # order: the award's number, date and amount (the tab's own "PO number"
    # is chosen where it is drawn, since a vendor PO keeps that name)
    "PO value": "Award amount",
    "The PO value": "The award amount",
    "PO date": "Award date",
    "Customer's purchase order": "Grant agreement",
    "Customer’s purchase order": "Grant agreement",
    # receivables
    "Total Receivables": "Pledges & Invoices Receivable",
    "A/R Aging": "Pledge Aging",
    "Accounts Receivable Aging": "Pledges Receivable Aging",
    "Monthly Revenue": "Monthly Revenue & Support",
    "Weekly Revenue": "Weekly Revenue & Support",
    "Revenue by Period": "Revenue & Support by Period",
    "Receivables": "Pledges & Invoices Receivable",
    "Revenue by Customer": "Revenue & Support by Donor",
}

# A contractor keeps every business word (Customer, Invoice, Estimate, Job:
# QuickBooks' own Contractor Edition renames almost nothing), so the
# construction dictionary is small — the one shorthand the trade speaks is
# "Sub" for a subcontractor. Must stay byte-identical with TERMS_CONSTRUCTION
# in app/static/js/terms.js (tests/test_terminology.py checks).
CONSTRUCTION: dict[str, str] = {
    "Subcontractor": "Sub",
    "Subcontractors": "Subs",
}

# Words that must never be mapped, whole or as a phrase start.
PROTECTED_WORDS = ("Sales", "Sales Tax", "Vendor", "Bill", "Estimate", "Payment")

# real_estate (#1696) keeps the business words: it has no dictionary
MODES = ("business", "nonprofit", "construction", "real_estate", "property_management")

# The dictionary for each non-business mode; business has none (identity).
_DICTS: dict[str, dict[str, str]] = {
    "nonprofit": NONPROFIT,
    "construction": CONSTRUCTION,
}


def _word_re(d: dict[str, str]) -> re.Pattern:
    # the article in front of a word is matched with it, so text() can keep
    # the two agreeing: "an invoice" is "a pledge", never "an pledge"
    return re.compile(
        r"\b(?:(an?)(\s+))?("
        + "|".join(re.escape(k) for k in sorted(d, key=len, reverse=True))
        + r")\b",
        re.IGNORECASE,
    )


# what a sentence may end with before the next one starts
_SENTENCE_END = re.compile(r"(?:^|[.!?:]\s+|\n\s*)$")


def _article(article: str, found: str, out: str, starts_sentence: bool) -> str:
    """The article that was in front of ``found``, agreeing with ``out``
    which now stands there: "an" before a consonant becomes "a" ("an
    invoice" -> "a pledge"), and "a" before a vowel becomes "an" ("a P&L
    report" -> "an Activities report"). A capital "A" changes only where
    it starts a sentence: anywhere else it may be a name ("Plan A")."""
    vowel = out[:1].lower() in "aeiou"
    if article.lower() == "an" and not vowel:
        return article[0]
    if vowel and found[:1].lower() not in "aeiou":
        if article == "a":
            return "an"
        if article == "A" and starts_sentence:
            return "An"
    return article


_WORD_RES: dict[str, re.Pattern] = {mode: _word_re(d) for mode, d in _DICTS.items()}


class Terms:
    """Callable dictionary: ``t("Invoice") -> "Pledge"`` in nonprofit mode,
    the key itself in business mode. Plurals and lowercase forms of known
    keys resolve too, so ``t("invoices") -> "pledges"``. Each company_type
    past "business" carries its own dictionary (see ``_DICTS``)."""

    def __init__(self, mode: str = "business"):
        self.mode = mode if mode in MODES else "business"

    @property
    def is_nonprofit(self) -> bool:
        return self.mode == "nonprofit"

    @property
    def is_construction(self) -> bool:
        return self.mode == "construction"

    @property
    def is_real_estate(self) -> bool:
        return self.mode == "real_estate"

    @property
    def is_property_management(self) -> bool:
        """Leases and the rent roll; the business words otherwise."""
        return self.mode == "property_management"

    @property
    def _dict(self) -> dict[str, str] | None:
        """This mode's word dictionary, or None in business mode."""
        return _DICTS.get(self.mode)

    @property
    def has_words(self) -> bool:
        """True when the mode swaps any words (nonprofit or construction) —
        the gate for running the dictionary over a message, so a third type
        is not silently left in business words."""
        return self._dict is not None

    def __call__(self, key: str) -> str:
        d = self._dict
        if not d or not key:
            return key
        if key in d:
            return d[key]
        if key.endswith("s") and key[:-1] in d:
            return d[key[:-1]] + "s"
        cap = key[0].upper() + key[1:]
        if cap != key and (cap in d or (cap.endswith("s") and cap[:-1] in d)):
            return self(cap).lower()
        return key

    def text(self, s: str) -> str:
        """Prose helper: swap every whole-word key inside a sentence,
        keeping the case of what was matched."""
        d = self._dict
        if not d or not s:
            return s

        def _word(found: str) -> str:
            exact = next((k for k in d if k.lower() == found.lower()), None)
            out = d[exact] if exact else found
            # "P&L" and "A/R" are upper-case as keys; matching them is
            # not a shouted sentence, so "P&L analysis" must not become
            # "ACTIVITIES analysis".
            if found.isupper() and not (exact or "").isupper():
                return out.upper()
            if found[0].islower():
                # a lower-case word in running text takes a lower-case phrase:
                # "equity" -> "net assets", not "net Assets" (2.16.0 gate). An
                # acronym inside the replacement keeps its capitals.
                return " ".join(
                    w if (w.isupper() and len(w) > 1) else w.lower()
                    for w in out.split(" ")
                )
            return out

        def _swap(m: re.Match) -> str:
            article, space, found = m.group(1), m.group(2), m.group(3)
            out = _word(found)
            if not article:
                return out
            starts = bool(_SENTENCE_END.search(s[max(0, m.start() - 8) : m.start()]))
            return _article(article, found, out, starts) + space + out

        return _WORD_RES[self.mode].sub(_swap, s)

    def text_keeping_addresses(self, s: str) -> str:
        """text() for a sentence that may hold an email address: the prose
        is reworded, a run of characters with an @ in it never is (an
        address is data: invoices@customer.example is nobody's address
        once "invoices" is swapped).

        The time taken grows with the length of the sentence and no
        faster, whatever is in it: one pass cuts it at its white space,
        and each stretch between two addresses is reworded whole (so a
        phrase of two words is still found)."""
        if not self._dict or not s:
            return s
        if "@" not in s:
            return self.text(s)
        out, prose = [], []
        for piece in _WHITE_SPACE.split(s):
            if "@" in piece:
                if prose:
                    out.append(self.text("".join(prose)))
                    prose = []
                out.append(piece)
            else:
                prose.append(piece)
        if prose:
            out.append(self.text("".join(prose)))
        return "".join(out)

    def worded(self, s: str) -> str:
        """A finished sentence in the company's words, by what it is made
        of: our own prose is reworded, and what a person typed (or anything
        else written as data) never is.

        AsWritten is data from end to end. A Sentence is our prose with the
        data it carries inside it (said()), so only its own words change:
        "Always CC: not an email address: not a customer." keeps the
        person's "not a customer". Any other text is prose, with its email
        addresses kept (text_keeping_addresses)."""
        if not self._dict or not s or isinstance(s, AsWritten):
            return s
        if isinstance(s, Sentence):
            return "".join(
                piece if is_data else self.text_keeping_addresses(piece)
                for piece, is_data in s.parts
            )
        return self.text_keeping_addresses(s)

    def slug(self, key: str) -> str:
        """Filename form: ``profit-loss`` / ``statement-of-activities``."""
        return re.sub(r"[^a-z0-9]+", "-", self(key).lower()).strip("-")

    def compact(self, key: str) -> str:
        """CamelCase form for document filenames: ``SalesReceipt`` / ``Donation``."""
        return re.sub(r"\W", "", self(key))


# white space, kept by split() so a sentence joins back as it was
_WHITE_SPACE = re.compile(r"(\s+)")


class AsWritten(str):
    """Text that is shown exactly as it is written: the vocabulary swap
    every HTTP error body passes through (app/main.py) leaves it alone.

    For a sentence that holds data and not only prose of ours: an email
    address, a mail server's reply, a document's own printed face, a
    person's name. Swapping whole words inside those turns
    invoices@customer.example into an address nobody was sent to. Whoever
    builds such a sentence words its prose itself."""

    __slots__ = ()


class Sentence(str):
    """A sentence of ours with data inside it: what a person typed, a
    record's own name, a file's name. It reads as the plain text it joins
    to, and it remembers which pieces are data, so the vocabulary swap
    (Terms.worded, at the boundary every HTTP error crosses) rewords the
    prose around them and never them. A nonprofit's refusal of an Always
    CC of "not a customer" says the person's "not a customer", not "not a
    donor".

    Built with said(); pieces join on with ``+`` and Sentence.join, and
    str() of an exception made with one gives it back, so a refusal that
    passes through ``str(exc)`` or is put together from several keeps its
    pieces. An f-string turns it back into plain text (all prose again):
    put a sentence together with said() and ``+``, not inside an f-string."""

    parts: tuple[tuple[str, bool], ...]

    def __new__(cls, *pieces):
        parts: list[tuple[str, bool]] = []
        for piece in pieces:
            if isinstance(piece, Sentence):
                parts.extend(piece.parts)
            elif isinstance(piece, AsWritten):
                parts.append((str.__str__(piece), True))
            elif piece is not None:
                parts.append((str(piece), False))
        parts = [(text, is_data) for text, is_data in parts if text]
        self = super().__new__(cls, "".join(text for text, _ in parts))
        self.parts = tuple(parts)
        return self

    def __str__(self) -> str:
        # str(exc) on an exception raised with a Sentence is the Sentence
        return self

    def __add__(self, other):
        if isinstance(other, str):
            return Sentence(self, other)
        return NotImplemented

    def __radd__(self, other):
        if isinstance(other, str):
            return Sentence(other, self)
        return NotImplemented

    def join(self, items) -> Sentence:  # type: ignore[override]
        """``sep.join(items)``, keeping the pieces of each item that is a
        Sentence (or AsWritten) and of the separator."""
        pieces: list = []
        for i, item in enumerate(items):
            if i:
                pieces.append(self)
            pieces.append(item)
        return Sentence(*pieces)


def said(template: str, *args, **kwargs) -> Sentence:
    """``template.format(*args, **kwargs)`` as a Sentence: the template's
    own words are ours (reworded for the company), and every value filled
    into it is data, shown exactly as it is (formatted by its field's
    spec). For a refusal that repeats what was typed:

        said("Class '{}' already exists", name)

    A value that is our own word ("invoice", a label) belongs in the
    template, or joined on with ``+``, not filled in."""
    fmt = string.Formatter()
    pieces: list = []
    auto = 0
    for literal, field, spec, conversion in fmt.parse(template):
        if literal:
            pieces.append(literal)
        if field is None:
            continue
        if field == "":
            field = str(auto)
            auto += 1
        value, _ = fmt.get_field(field, args, kwargs)
        value = fmt.convert_field(value, conversion)
        pieces.append(AsWritten(fmt.format_field(value, spec or "")))
    return Sentence(*pieces)


_INVOICE_WORD = re.compile(r"(\binvoic\w*)", re.IGNORECASE)


def keeping_invoice_words(s: str) -> Sentence:
    """A sentence of ours whose "invoice" is always an invoice: the
    vocabulary swap (Terms.worded) rewords the rest of it ("job" -> "grant")
    and never its invoice words (invoice, invoices, invoiced, invoicing).

    A billing schedule milestone is billed on an invoice, never a pledge,
    on a nonprofit too (it prints as an Invoice, donor_documents.
    invoice_doc_kind), so "ready to invoice" must not become "ready to
    pledge" (NEW-289). app/static/js/billing_schedule.js keeps the same
    words in BillingSchedulePage.say."""
    return Sentence(
        *(
            AsWritten(piece) if i % 2 else piece
            for i, piece in enumerate(_INVOICE_WORD.split(s))
        )
    )


def document_reference(face: str, number, name: str | None = None) -> str:
    """The text a posting writes for itself — "Invoice #1081 - Boise Neon
    Supply", "Pledge #1081 - Grant Foundation" — from the document's own
    face (donor_documents.document_label), never from the company's
    vocabulary: a nonprofit's program-fee invoice stays an Invoice in its
    ledger because it prints as one.

    DISPLAY text, written once at posting time and never parsed: the
    ledger keys documents by source_type and source_id, and the payment
    providers by their own ids and metadata. History keeps the words in
    use when it was posted; nothing rewrites it.
    """
    ref = f"{face} #{number}"
    return f"{ref} - {name}" if name else ref


def terms_for(settings: dict | None) -> Terms:
    """Build from a settings dict (``get_all_settings``)."""
    return Terms((settings or {}).get("company_type", "business"))


def terms_from_db(db) -> Terms:
    from app.services.settings_service import get_setting_raw

    return Terms(get_setting_raw(db, "company_type") or "business")
