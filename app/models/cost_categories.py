# ============================================================================
# Cost categories (#1206): how a cost passed through to a customer is
# grouped on the invoice, marked up and posted. "Consultant services" and
# "Reimbursable expenses" come with every company, not in use; a company
# turns on the ones it wants and adds its own (Settings, Cost categories).
# With none in use nothing else in the program mentions them.
# ============================================================================

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    func,
    true,
)
from sqlalchemy.orm import relationship

from app.database import Base

# Where a billed cost posts. "item": to the account of the item the line is
# on, as any line does. "cost_account": back to the account the cost itself
# was entered to, so the expense nets to nothing. "income_account": to the
# income account chosen for the category, beside the expense.
POST_ITEM = "item"
POST_COST_ACCOUNT = "cost_account"
POST_INCOME_ACCOUNT = "income_account"
POSTINGS = (POST_ITEM, POST_COST_ACCOUNT, POST_INCOME_ACCOUNT)


class CostCategory(Base):
    __tablename__ = "cost_categories"
    __table_args__ = (
        CheckConstraint(
            "posting IN ('item', 'cost_account', 'income_account')",
            name="ck_cost_categories_posting",
        ),
        CheckConstraint("markup_pct >= 0", name="ck_cost_categories_markup_pct"),
    )

    id = Column(Integer, primary_key=True, index=True)
    # also the heading the category prints under
    name = Column(String(100), nullable=False, unique=True)
    sort_order = Column(Integer, nullable=False, default=0, server_default="0")
    # the markup a cost picked in this category starts from
    markup_pct = Column(Numeric(7, 4), nullable=False, default=0, server_default="0")
    markup_own_line = Column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    # where markup posts; blank: with the item's account
    markup_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True)
    posting = Column(
        String(20), nullable=False, default=POST_ITEM, server_default=POST_ITEM
    )
    income_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default=true())

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    markup_account = relationship("Account", foreign_keys=[markup_account_id])
    income_account = relationship("Account", foreign_keys=[income_account_id])
