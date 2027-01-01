# ============================================================================
# Items — the products & services that appear on invoice lines.
# The QuickBooks SDK exposed these as "ItemRef" entries; our ItemType
# values map onto qbXMLItemTypeEnum from the QBFC library.
#
# Phase 11: Added inventory tracking (quantity_on_hand, reorder_point,
# weighted-average cost via InventoryMovement ledger). QB2003 stored these
# in ITEM.DAT fields 0x14-0x18; we split them into a proper ledger table.
# ============================================================================

import enum

from sqlalchemy import (
    Column,
    Integer,
    String,
    Enum,
    Boolean,
    Numeric,
    Date,
    DateTime,
    Text,
    ForeignKey,
    func,
    true,
)
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.versioned import Versioned


class ItemType(str, enum.Enum):
    PRODUCT = "product"  # itInventory in qbXML
    SERVICE = "service"  # itService
    MATERIAL = "material"  # itNonInventory — renamed for clarity
    LABOR = "labor"  # itOtherCharge — labor/hourly billing


# The item types that can hold stock, matching the form's Inventory Tracking
# fieldset. A service or labor item with track_inventory forced on via the API
# is not one of these, so it never posts an opening movement or value.
TRACKABLE_ITEM_TYPES = (ItemType.PRODUCT, ItemType.MATERIAL)


class MovementType(str, enum.Enum):
    """Reason for an inventory movement row."""

    PURCHASE = "purchase"  # received via bill (+qty, updates weighted avg cost)
    SALE = "sale"  # shipped via invoice (-qty, posts COGS)
    ADJUSTMENT = "adjustment"  # manual adjustment (inventory count, shrinkage, etc.)
    RETURN_IN = "return_in"  # customer return (+qty)
    RETURN_OUT = "return_out"  # vendor return (-qty)
    VOID = "void"  # reversal of a sale/purchase (opposite sign)


class Item(Versioned, Base):
    __tablename__ = "items"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    # A short code the item is found by ("2x6-16"), optional and unique when
    # set (#445). The routes also refuse one that differs only in capitals.
    code = Column(String(50), nullable=True, unique=True, index=True)
    item_type = Column(Enum(ItemType), nullable=False)
    description = Column(Text, nullable=True)
    rate = Column(Numeric(17, 4), default=0)  # unit price, to 4 places
    cost = Column(
        Numeric(17, 4), default=0
    )  # standard/last cost; weighted avg lives in `avg_cost`
    income_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True)
    expense_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True)
    is_taxable = Column(Boolean, default=True)
    # On an invoice sent through Stripe Invoicing (#1692): the code Stripe Tax
    # decides the tax by (none: by the item's type), and the product there,
    # for a company that keeps its items at Stripe.
    stripe_tax_code = Column(String(20), nullable=True)
    stripe_product_id = Column(String(100), nullable=True)
    # The company's own fields (#2015): plain text, up to 200 characters
    # each, named in Settings (a bin, a shelf). The keys stay custom1 to
    # custom5 whatever the company calls them: services/item_custom_fields.py.
    custom1 = Column(String(200), nullable=True)
    custom2 = Column(String(200), nullable=True)
    custom3 = Column(String(200), nullable=True)
    custom4 = Column(String(200), nullable=True)
    custom5 = Column(String(200), nullable=True)
    is_active = Column(Boolean, default=True)
    # A discount or concession item (#639): a line on it may carry a
    # negative price, which comes off the item's income account. The item a
    # QuickBooks Online discount came in on was marked the same way by the
    # migration that added the column (d2f7a9c4e6b1), so one rule covers
    # both: services/discount_items.py.
    allows_negative_price = Column(Boolean, default=False, nullable=False)
    # Whether a line may carry a fraction of this item (#1885). Off, the
    # item takes whole quantities only; so does every item while the
    # company's "Allow fractional quantities" setting is off. The rule is
    # services/whole_quantities.py, takes_whole_only.
    allows_fractional_quantity = Column(
        Boolean, default=True, nullable=False, server_default=true()
    )

    # ---- Phase 11: inventory tracking ----
    # Only items with track_inventory=True hit the inventory ledger; the rest
    # (services, labor, non-inventory materials) bypass it entirely.
    track_inventory = Column(Boolean, default=False, nullable=False)
    quantity_on_hand = Column(Numeric(14, 4), default=0, nullable=False)
    reorder_point = Column(Numeric(14, 4), default=0, nullable=False)
    avg_cost = Column(
        Numeric(14, 4), default=0, nullable=False
    )  # weighted average unit cost
    asset_account_id = Column(
        Integer, ForeignKey("accounts.id"), nullable=True
    )  # defaults to Inventory (1300)

    # the cost category a line on this item starts in (#1206)
    cost_category_id = Column(Integer, ForeignKey("cost_categories.id"), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    income_account = relationship("Account", foreign_keys=[income_account_id])
    expense_account = relationship("Account", foreign_keys=[expense_account_id])
    asset_account = relationship("Account", foreign_keys=[asset_account_id])
    movements = relationship(
        "InventoryMovement", back_populates="item", cascade="all, delete-orphan"
    )


class InventoryMovement(Base):
    """Per-item ledger row. Every change to quantity_on_hand writes one of
    these, giving a full audit trail plus the ability to rebuild qty/avg_cost
    deterministically from history.
    """

    __tablename__ = "inventory_movements"

    id = Column(Integer, primary_key=True, index=True)
    item_id = Column(Integer, ForeignKey("items.id"), nullable=False, index=True)
    date = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    movement_type = Column(Enum(MovementType), nullable=False)
    # Signed quantity: +1.000 for purchases/returns-in, -1.000 for sales/returns-out
    quantity = Column(Numeric(14, 4), nullable=False)
    unit_cost = Column(Numeric(14, 4), nullable=False)  # cost at time of movement
    # Denormalized running state (post-movement). Cheap sanity check + fast qty queries.
    balance_qty = Column(Numeric(14, 4), nullable=False)
    balance_avg_cost = Column(Numeric(14, 4), nullable=False)
    # Source document linkage (nullable for manual adjustments)
    source_type = Column(String(32), nullable=True)  # "invoice" | "bill" | "adjustment"
    source_id = Column(Integer, nullable=True)
    transaction_id = Column(
        Integer, ForeignKey("transactions.id"), nullable=True
    )  # COGS/inventory JE
    memo = Column(Text, nullable=True)
    # A VOID movement names the SALE movement it reverses (#622), so a later
    # reversal knows exactly what each posting has left and comes off the
    # same accounts at the same cost. A credit memo's RETURN_IN names the
    # SALE posting its cost comes back against, and the memo's void names
    # the RETURN_IN it takes out (#641). Null on rows from before 2.30.
    reverses_movement_id = Column(
        Integer, ForeignKey("inventory_movements.id"), nullable=True, index=True
    )

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    item = relationship("Item", back_populates="movements")
    transaction = relationship("Transaction", foreign_keys=[transaction_id])


class InventoryAdjustment(Base):
    """One inventory adjustment of several items (#801): a count that moves
    twenty items is one adjustment, with one journal entry for the lot.
    Its lines are its movements, source_type "inventory_adjustment" and
    source_id this id, one per item, so an item's history names the
    adjustment it was part of. A one-item adjustment made on the item
    (POST /api/items/{id}/adjust) is not one of these: it keeps its own
    source_type "adjustment", as before."""

    __tablename__ = "inventory_adjustments"

    id = Column(Integer, primary_key=True, index=True)
    date = Column(Date, nullable=False)
    memo = Column(Text, nullable=True)
    # the entry the adjustment posted; None when every line moved stock at
    # no cost, so there was nothing to post
    transaction_id = Column(Integer, ForeignKey("transactions.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    transaction = relationship("Transaction", foreign_keys=[transaction_id])
