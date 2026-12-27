# ============================================================================
# Leases and the rent roll — a landlord's tenants, what each one pays and for
# how long.
#
# A property is a customer and each tenant a sub-customer under it (#638,
# app/services/sub_customers.py). A lease is the agreement with one tenant:
# the unit or suite, its square feet, the kind of lease (gross, modified
# gross, triple net), the term, the monthly base rent and the rent steps
# that change it, the monthly recoveries the tenant is billed on account
# (CAM, taxes, insurance), and the security deposit held.
#
# Nothing here posts. A lease's monthly bill is an ordinary recurring
# invoice (app/models/recurring.py), set up from the lease and tied to it:
# each installment is priced at the rent in effect on its date, so a rent
# step needs no one to remember it. The rent roll is read from the leases,
# the rent steps and the tenants' balances, never stored. See
# app/services/leases.py.
# ============================================================================

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.orm import relationship

from app.database import Base

# gross: the landlord pays the building's costs; modified_gross: some of
# them are passed through; nnn: the tenant pays its share of taxes,
# insurance and maintenance (billed as recoveries)
LEASE_TYPES = ("gross", "modified_gross", "nnn")


class Lease(Base):
    __tablename__ = "leases"

    id = Column(Integer, primary_key=True, index=True)
    # The tenant: a customer, usually a sub-customer of the property
    customer_id = Column(
        Integer, ForeignKey("customers.id"), nullable=False, index=True
    )
    unit = Column(String(100), nullable=True)  # "Suite 4", "Bay 2", "Garage 3"
    square_feet = Column(Numeric(12, 2), nullable=True)
    lease_type = Column(String(20), nullable=False, default="gross")
    start_date = Column(Date, nullable=False)
    # NULL: month to month. A date past with no move-out date is a tenant
    # holding over: billed month to month until one is entered.
    end_date = Column(Date, nullable=True)
    # The base rent a month from the start date; rent steps change it later
    monthly_rent = Column(Numeric(15, 2), nullable=False, default=0)
    # Billed each month on account of the tenant's share of the building's
    # costs (CAM, real estate taxes, insurance): the estimate, not the
    # year-end true-up
    monthly_recoveries = Column(Numeric(15, 2), nullable=False, default=0)
    # The deposit the landlord holds (the liability is in the books; this is
    # what the lease says)
    security_deposit = Column(Numeric(15, 2), nullable=False, default=0)
    # The items the monthly bill uses: rent, and recoveries
    rent_item_id = Column(Integer, ForeignKey("items.id"), nullable=True)
    recoveries_item_id = Column(Integer, ForeignKey("items.id"), nullable=True)
    # A month the tenant is in for only part of is billed by the day, unless
    # the lease says a whole month is owed
    prorate = Column(Boolean, nullable=False, default=True, server_default=true())
    # The last day the lease's bills have covered (or that was billed some
    # other way before they began), so no day is billed twice
    billed_through = Column(Date, nullable=True)
    # The day the tenant left: the lease is off the rent roll from then on,
    # and its billing ends. Nothing else ends it.
    move_out_date = Column(Date, nullable=True)
    notes = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    customer = relationship("Customer")
    rent_item = relationship("Item", foreign_keys=[rent_item_id])
    recoveries_item = relationship("Item", foreign_keys=[recoveries_item_id])
    # The recurring invoice that bills it, once set up. The schedule names
    # the lease (recurring_invoices.lease_id), so deleting it leaves nothing
    # here to point at whatever SQLite next gives its id to.
    recurring_invoice = relationship(
        "RecurringInvoice", back_populates="lease", uselist=False
    )
    steps = relationship(
        "LeaseRentStep",
        back_populates="lease",
        cascade="all, delete-orphan",
        order_by="LeaseRentStep.effective_date",
    )


class LeaseRentStep(Base):
    """A scheduled change of the base rent: from this date, this much a
    month. A 3% annual bump is one step a year."""

    __tablename__ = "lease_rent_steps"
    __table_args__ = (
        UniqueConstraint("lease_id", "effective_date", name="uq_lease_rent_step_date"),
    )

    id = Column(Integer, primary_key=True, index=True)
    lease_id = Column(
        Integer,
        ForeignKey("leases.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    effective_date = Column(Date, nullable=False)
    monthly_rent = Column(Numeric(15, 2), nullable=False)

    lease = relationship("Lease", back_populates="steps")
