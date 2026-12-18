# ============================================================================
# Tax lines — which line of a tax worksheet each account's activity lands on
# Feature 19: Tax Report Export — Schedule C, and the entity returns (#488)
# #1574: a company's own tax lines, editable, per worksheet
# ============================================================================

from sqlalchemy import (
    Boolean,
    Column,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import relationship

from app.database import Base


class TaxCategoryMapping(Base):
    """The mapping from before 2.33.0: one string per account ("Line 18",
    "Schedule C, Line 20b", or a label of its own), read against whichever
    return the company files. Still honored by a worksheet that has not been
    changed yet (app/services/tax_lines.py), and still written by
    POST /api/tax/mappings."""

    __tablename__ = "tax_category_mappings"

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(Integer, ForeignKey("accounts.id"), nullable=False, unique=True)
    tax_line = Column(String(100), nullable=False)  # e.g. "Schedule C, Line 1"

    account = relationship("Account", backref="tax_mapping")


class TaxWorksheet(Base):
    """A company's saved copy of one tax worksheet (#1574): Schedule C,
    Form 1065, Form 1120, Form 1120-S, or the company's own lines. A
    worksheet with no row here is its starting set exactly as SlowBooks Pro
    ships it; the first change saves it."""

    __tablename__ = "tax_worksheets"

    id = Column(Integer, primary_key=True, index=True)
    # schedule_c, form_1065, form_1120, form_1120s, own
    slug = Column(String(20), nullable=False, unique=True)
    # the starting set its lines came from (app/services/tax_lines.py
    # STARTING_SETS); it decides the default line of an account not placed
    # by hand, and the summary rows
    starting_set = Column(String(30), nullable=False)
    # the worksheet the Tax Reports page draws, when the company has chosen
    # one; none chosen follows the entity type, as before 2.33.0
    draws_report = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )

    lines = relationship(
        "TaxLine",
        back_populates="worksheet",
        cascade="all, delete-orphan",
        order_by="TaxLine.position",
    )


class TaxLine(Base):
    """One line of a saved worksheet. `key` names it for good (the starting
    set's line number, or u1, u2… for a line the company added); `code` and
    `label` are what the report prints, and the company may change both."""

    __tablename__ = "tax_lines"
    __table_args__ = (UniqueConstraint("worksheet_id", "key"),)

    id = Column(Integer, primary_key=True, index=True)
    worksheet_id = Column(
        Integer, ForeignKey("tax_worksheets.id", ondelete="CASCADE"), nullable=False
    )
    key = Column(String(10), nullable=False)
    code = Column(String(10), nullable=False, default="")
    label = Column(String(120), nullable=False)
    # receipts, returns, cost, income or expense: which total it adds to
    kind = Column(String(10), nullable=False)
    position = Column(Integer, nullable=False, default=0)

    worksheet = relationship("TaxWorksheet", back_populates="lines")


class TaxLineAssignment(Base):
    """An account the company placed by hand on a saved worksheet: on the
    line `line_key`, or on no line when it is null. An account with no row
    takes its default line."""

    __tablename__ = "tax_line_assignments"
    __table_args__ = (UniqueConstraint("worksheet_id", "account_id"),)

    id = Column(Integer, primary_key=True, index=True)
    worksheet_id = Column(
        Integer, ForeignKey("tax_worksheets.id", ondelete="CASCADE"), nullable=False
    )
    account_id = Column(Integer, ForeignKey("accounts.id"), nullable=False)
    line_key = Column(String(10), nullable=True)
