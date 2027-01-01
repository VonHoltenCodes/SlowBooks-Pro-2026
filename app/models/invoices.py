# ============================================================================
# Invoices — header + line items.
# Every invoice generates a balanced journal entry (see transactions.py).
# ============================================================================
# Fun fact: QB2003 hardcoded a max of 14 characters for invoice numbers.
# We lifted that to 50 because it's not 2003 anymore. Mostly.
# ============================================================================

import enum
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Integer,
    String,
    Date,
    Numeric,
    DateTime,
    Text,
    Enum,
    ForeignKey,
    event,
    false,
    func,
    select,
)
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.versioned import Versioned
from app.models.column_types import DocumentTaxRate


class InvoiceStatus(str, enum.Enum):
    # Not in the books: no posting, nothing owed, no stock moved. Saved with
    # "Save As Draft" and posted when its Post button is pressed.
    DRAFT = "draft"
    # In the books and not marked sent: what an ordinary save makes.
    OPEN = "open"
    SENT = "sent"
    PARTIAL = "partial"
    PAID = "paid"
    VOID = "void"


# The statuses of an invoice that is not in the books, so no figure counts it,
# and of one that is and still has money to come.
INVOICE_NOT_POSTED = (InvoiceStatus.VOID, InvoiceStatus.DRAFT)
INVOICE_OPEN = (InvoiceStatus.OPEN, InvoiceStatus.SENT, InvoiceStatus.PARTIAL)


def _new_pay_token(context):
    """A new invoice's pay token: none for one kept off online payment
    (#1295) or saved as a draft, whose row says so in the same INSERT."""
    row = context.get_current_parameters()
    if row.get("no_online_payment") or row.get("status") == InvoiceStatus.DRAFT:
        return None
    return str(uuid.uuid4())


class Invoice(Versioned, Base):
    __tablename__ = "invoices"

    id = Column(Integer, primary_key=True, index=True)
    invoice_number = Column(String(50), unique=True, nullable=False)
    customer_id = Column(
        Integer, ForeignKey("customers.id"), nullable=False, index=True
    )
    status = Column(Enum(InvoiceStatus), default=InvoiceStatus.OPEN, index=True)

    date = Column(Date, nullable=False, index=True)
    due_date = Column(Date, nullable=True)
    terms = Column(String(50), default="Net 30")
    # The list entry these terms named when the invoice was saved (#664),
    # whose rule gives its discount; NULL for text that named none then
    # (free text, or a invoice from before the list), which keeps the old
    # reading of "Net N" and nothing more, however the list changes later.
    payment_term_id = Column(Integer, ForeignKey("payment_terms.id"), nullable=True)
    po_number = Column(String(100), nullable=True)
    # The customer contact this invoice is addressed to ("Attn:", #1231).
    contact_id = Column(
        Integer,
        ForeignKey("contacts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    # The contact's name as it was when it was picked (#1231): an issued
    # document prints the name it was issued with after the contact is
    # renamed, or its row goes and contact_id is cleared.
    contact_name = Column(String(200), nullable=True)

    bill_address1 = Column(String(200), nullable=True)
    bill_address2 = Column(String(200), nullable=True)
    bill_city = Column(String(100), nullable=True)
    bill_state = Column(String(50), nullable=True)
    bill_zip = Column(String(20), nullable=True)
    # Whom the invoice was billed to, frozen with the street above when
    # the invoice is made (#638; 2.31.1 gate, W-59): the parent of a
    # sub-customer billed with it, else the customer itself. The printed
    # Bill To block comes from these alone (name, street, country, and
    # "For: <sub-customer>" when bill_to_customer_id is not the customer),
    # so a move or a flag change afterwards does not alter a printed
    # invoice. Set with the street by the paths that make an invoice or
    # move it to another customer (sub_customers.invoice_addresses), else
    # filled on insert from the customer (_freeze_bill_to below); rows
    # from before are backfilled from the customer they were billed to at
    # the upgrade.
    bill_to_customer_id = Column(Integer, nullable=True)
    bill_to_name = Column(String(200), nullable=True)
    bill_to_country = Column(String(100), nullable=True)

    ship_address1 = Column(String(200), nullable=True)
    ship_address2 = Column(String(200), nullable=True)
    ship_city = Column(String(100), nullable=True)
    ship_state = Column(String(50), nullable=True)
    ship_zip = Column(String(20), nullable=True)
    # The Ship To's country, frozen with the ship-to street when the
    # invoice is made (2.31.1 gate, round 3): the printed Ship To read it
    # off the customer at print time, so an old invoice printed its frozen
    # Austin street over the country the customer moved to since. The
    # customer's own ship country, never the payer's (the Ship To is the
    # customer's). Set with the ship-to by the paths that make an invoice
    # or move it (sub_customers.invoice_addresses), else on insert
    # (_freeze_bill_to below); a request may give it as it gives the ship
    # street. Rows from before are backfilled from each invoice's customer.
    ship_to_country = Column(String(100), nullable=True)

    subtotal = Column(Numeric(15, 2), default=0)
    tax_rate = Column(
        DocumentTaxRate, nullable=False, default=0, server_default="0"
    )  # a fraction: 8.875% is 0.08875
    tax_amount = Column(Numeric(15, 2), default=0)
    total = Column(Numeric(15, 2), default=0)
    amount_paid = Column(Numeric(15, 2), default=0)
    balance_due = Column(Numeric(15, 2), default=0)

    # Construction progress billing (#555): the retainage this invoice holds
    # back (to Retainage Receivable, 1150) and any held retainage it bills
    # back (released from 1150), and the owner pay application it came from.
    # All zero/null on an ordinary invoice.
    retainage_held = Column(Numeric(15, 2), nullable=False, default=0)
    retainage_released = Column(Numeric(15, 2), nullable=False, default=0)
    pay_application_id = Column(
        Integer,
        ForeignKey("pay_applications.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    notes = Column(Text, nullable=True)
    transaction_id = Column(
        Integer, ForeignKey("transactions.id"), nullable=True, index=True
    )

    # Online payments (Stripe / any registered provider)
    payment_token = Column(
        String(36),
        unique=True,
        nullable=True,
        index=True,
        default=_new_pay_token,
    )
    stripe_checkout_session_id = Column(String(255), nullable=True)
    # No online payment (#1295): the invoice is paid some other way and is
    # never collected online. It has no payment_token (cleared on every
    # insert and update, see _no_pay_token), so no pay link, no /pay/
    # page and no checkout reach it; a payment entered in the app or
    # through the API applies to it by its id as on any invoice. Off on
    # every invoice there was before.
    no_online_payment = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    # Most recent checkout attempt: which provider, and its session/order id.
    # checkout_external_id is indexed because providers without metadata
    # passthrough (Square) resolve the invoice by this id on webhook/poll.
    checkout_provider = Column(String(20), nullable=True)
    checkout_external_id = Column(String(255), nullable=True, index=True)
    # The number Stripe gave an invoice it sent (#1692); the rest of what
    # Stripe holds is in stripe_invoices.
    stripe_invoice_number = Column(String(50), nullable=True)

    # Class tracking dimension (QB-style); NULL groups with Uncategorized
    class_id = Column(Integer, ForeignKey("classes.id"), nullable=True, index=True)
    # Job-costing dimension (QB "Customer:Job"); NULL = no job
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=True, index=True)

    # Sales receipt = invoice + payment entered as one step (QB's "Enter
    # Sales Receipts"). Stored as a regular Invoice so reports, PDFs, and
    # exports need no special casing; the flag drives the dedicated list
    # and QB interop typing.
    is_sales_receipt = Column(
        Boolean, nullable=False, default=False, server_default=false(), index=True
    )
    # The document's "Tax exempt" switch (#864), an invoice's and a sales
    # receipt's alike: on, no line is taxed and the PDF says so under the
    # totals. A new one starts as its job is, else its customer.
    tax_exempt = Column(Boolean, nullable=False, server_default=false())
    # Its own copy of the job's exemption certificate (#864), taken when it
    # is made exempt and never changed by a later edit of the job's.
    exempt_certificate_number = Column(String(50), nullable=True)
    exempt_certificate_state = Column(String(20), nullable=True)
    exempt_certificate_kind = Column(String(20), nullable=True)
    exempt_certificate_expires = Column(Date, nullable=True)

    # Multi-currency: document currency + rate it was booked at (GL is home)
    currency = Column(String(3), nullable=True)
    exchange_rate = Column(Numeric(18, 8), nullable=True)

    # Nonprofit: a pledge prints as one (a nonprofit still invoices program
    # fees); a donation receipt states what the donor got back so the
    # deductible portion prints (IRS Pub. 1771). recurring_invoice_id links
    # a generated invoice to its template for the pledge report.
    is_pledge = Column(Boolean, nullable=False, default=False, server_default=false())
    fair_value_amount = Column(Numeric(15, 2), nullable=True)
    fair_value_description = Column(String(200), nullable=True)
    recurring_invoice_id = Column(
        Integer, ForeignKey("recurring_invoices.id"), nullable=True, index=True
    )

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    customer = relationship("Customer", backref="invoices")
    contact = relationship("Contact", foreign_keys=[contact_id], lazy="selectin")
    lines = relationship(
        "InvoiceLine",
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="InvoiceLine.line_order",
    )
    transaction = relationship("Transaction", foreign_keys=[transaction_id])


@event.listens_for(Invoice, "before_insert")
@event.listens_for(Invoice, "before_update")
def _no_pay_token(_mapper, _connection, target):
    """An invoice kept off online payment holds no pay token (#1295), on
    whatever path saves it: the form and the API, Duplicate, a recurring
    schedule, an importer. A token a maker set is cleared before the row is
    written, and one held when the switch goes on goes with that save; the
    column's default (_new_pay_token) makes none for it. A draft holds none
    either: it is not owed, so there is nothing to pay; posting gives it
    one."""
    if target.no_online_payment or target.status == InvoiceStatus.DRAFT:
        target.payment_token = None


@event.listens_for(Invoice, "before_insert")
def _freeze_bill_to(_mapper, connection, target):
    """Freeze whom a new invoice is billed to (W-59), and its Ship To's
    country, unless the maker set them: create, Duplicate, Convert and the
    QuickBooks Online carry-over set the whole Bill To with the street, and
    the Ship To's country with the ship-to, through
    sub_customers.invoice_addresses, as an edit to another customer does.
    The scheduler's recurring invoices and a pay application's invoice
    take them the same way. One query on the customer and its parent, so
    every other path that makes an invoice (the IIF and QuickBooks report
    importers, which write no street) freezes the same thing without each
    saying so."""
    from app.services.tax_exemption import fill_tax_exempt

    fill_tax_exempt(connection, target)
    if target.customer_id is None:
        return
    if target.bill_to_name is not None and target.ship_to_country is not None:
        return
    freeze_bill_to(connection, target)


def freeze_bill_to(connection, target) -> None:
    """Fill what a new invoice was made without from its customer as it is
    now: the frozen Bill To when ``bill_to_name`` is unset (the parent of a
    sub-customer billed with it, else the customer), and the Ship To's
    country when ``ship_to_country`` is (the customer's own ship country,
    whoever is billed). What the maker set stays. Called on insert (see
    _freeze_bill_to); the paths that make an invoice or move it to another
    customer set both through app.services.sub_customers.invoice_addresses
    (2.31.1 gate, W-72)."""
    if target.customer_id is None:
        return
    from app.models.contacts import Customer

    c = Customer.__table__
    parent = c.alias("parent")
    row = connection.execute(
        select(
            c.c.id,
            c.c.name,
            c.c.bill_country,
            c.c.bill_with_parent,
            c.c.ship_country,
            parent.c.id,
            parent.c.name,
            parent.c.bill_country,
        )
        .select_from(c.outerjoin(parent, parent.c.id == c.c.parent_customer_id))
        .where(c.c.id == target.customer_id)
    ).first()
    if row is None:
        return
    cid, name, country, billed_with_parent, ship_country, pid, pname, pcountry = row
    if target.ship_to_country is None:
        target.ship_to_country = ship_country
    if target.bill_to_name is not None:
        return
    if billed_with_parent and pid is not None:
        target.bill_to_customer_id = pid
        target.bill_to_name = pname
        target.bill_to_country = pcountry
    else:
        target.bill_to_customer_id = cid
        target.bill_to_name = name
        target.bill_to_country = country


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"

    id = Column(Integer, primary_key=True, index=True)
    invoice_id = Column(
        Integer, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False
    )
    item_id = Column(Integer, ForeignKey("items.id"), nullable=True, index=True)
    description = Column(Text, nullable=True)
    quantity = Column(Numeric(12, 4), default=1)
    # Unit price to four places: bulk goods are priced like $0.045 a box.
    # The line amount is still rounded to the cent (accounting._q).
    rate = Column(Numeric(17, 4), default=0)
    amount = Column(Numeric(15, 2), default=0)
    class_name = Column(String(100), nullable=True)
    # Per-line job / class; NULL falls back to the transaction header
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=True, index=True)
    class_id = Column(Integer, ForeignKey("classes.id"), nullable=True, index=True)
    cost_code_id = Column(
        Integer, ForeignKey("cost_codes.id"), nullable=True, index=True
    )
    # Per-line cost type and unit cost, carried over from the estimate a
    # converted invoice came from (#551) so the cost basis isn't lost; NULL
    # on an ordinary invoice line.
    cost_type = Column(String(20), nullable=True)
    unit_cost = Column(Numeric(12, 4), nullable=True)
    # Per-line sales tax (default: the item's flag, or taxable). A customer-
    # owned-device repair is labor with no tax; the part on the same invoice
    # is taxed.
    is_taxable = Column(Boolean, nullable=False, default=True)
    line_order = Column(Integer, default=0)
    # The cost category the line prints under (#1206), with its name and
    # place as they were when the line was saved: an invoice already sent
    # reads the same after the category is renamed. NULL: no category.
    cost_category_id = Column(
        Integer, ForeignKey("cost_categories.id"), nullable=True, index=True
    )
    cost_category_name = Column(String(100), nullable=True)
    cost_category_order = Column(Integer, nullable=True)
    # the line is the category's markup, not a charge of its own
    is_category_markup = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    # Where the line posts when its category says so, settled when the line
    # is saved: the billed cost, and the markup on it. NULL: the item's
    # account, as any line. services/cost_categories.py reads them.
    post_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True)
    markup_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True)

    invoice = relationship("Invoice", back_populates="lines")
    item = relationship("Item")
    # Bill job costs (#1206): the costs this line bills to the customer.
    billed_costs = relationship(
        "InvoiceLineCost",
        back_populates="invoice_line",
        cascade="all, delete-orphan",
        order_by="InvoiceLineCost.id",
        # read with the lines, in one query for all of them: an invoice
        # list answers every line's costs without a query per line
        lazy="selectin",
    )


class InvoiceLineCost(Base):
    """Bill job costs (#1206): one cost, or part of one, billed to the
    job's customer on an invoice line.

    The cost is a bill line or an expense's debit line marked billable. A
    row says how much of it, at cost, the invoice line bills; what a cost
    has left to bill is its amount less the rows that name it. A cost can
    be billed in parts on several invoices, and one invoice line can carry
    several costs. A row is a record, never a posting: the invoice line
    posts as any line does. Voiding the invoice, or saving it without the
    line, deletes the row, so every row there is belongs to a live
    invoice."""

    __tablename__ = "invoice_line_costs"
    __table_args__ = (
        CheckConstraint(
            "(bill_line_id IS NOT NULL AND transaction_line_id IS NULL) OR "
            "(bill_line_id IS NULL AND transaction_line_id IS NOT NULL)",
            name="ck_invoice_line_costs_one_source",
        ),
        CheckConstraint("amount > 0", name="ck_invoice_line_costs_amount"),
    )

    id = Column(Integer, primary_key=True, index=True)
    invoice_id = Column(
        Integer,
        ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    invoice_line_id = Column(
        Integer,
        ForeignKey("invoice_lines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # exactly one of the two: the cost on a bill, or on an expense
    bill_line_id = Column(
        Integer, ForeignKey("bill_lines.id"), nullable=True, index=True
    )
    transaction_line_id = Column(
        Integer, ForeignKey("transaction_lines.id"), nullable=True, index=True
    )
    # the part of the cost billed, at cost (before markup)
    amount = Column(Numeric(15, 2), nullable=False)
    # the markup it was billed at, a percent; kept for the record (the
    # invoice line's own rate is what posts)
    markup_pct = Column(Numeric(7, 4), nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    invoice_line = relationship("InvoiceLine", back_populates="billed_costs")
