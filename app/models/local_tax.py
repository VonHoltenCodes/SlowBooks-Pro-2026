# ============================================================================
# Local payroll taxes (#1691): the municipalities a company withholds for.
#
# A company enters its jurisdictions and their rates, the way a union local's
# sheet is entered. For Pennsylvania the form can fill them from the state's
# own register (DCED's Municipal Statistics), which SlowBooks Pro carries
# (app/services/local_tax_register.py); every figure stays the company's to
# change.
#
#   LocalTaxJurisdiction  a municipality (or a school district, a county): its
#                         name, state and code, the collectors it is paid
#                         through and the liability account it is owed from.
#   LocalTaxRate          its rates from a date: the resident and nonresident
#                         earned income tax and the Local Services Tax for a
#                         year. The latest one dated on or before a pay date
#                         is in force.
#   PayStubLocalTax       what a pay stub was charged, frozen with the stub:
#                         one row for the earned income tax and one for the
#                         Local Services Tax. The pay stub's lines, the W-2,
#                         the quarterly report and Make Bill all read these,
#                         never the jurisdiction's rates.
#
# See app/services/local_tax.py for the rules and where they come from.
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
)
from sqlalchemy.orm import relationship

from app.database import Base

EIT = "eit"  # earned income tax (a wage tax under any other name)
LST = "lst"  # Local Services Tax (a flat amount a year)

# Why an employee is exempt from the Local Services Tax. "low_income" ends by
# itself when the year's pay reaches the state's threshold; "withheld_elsewhere"
# (a principal employer withholds it, or the payroll before SlowBooks Pro
# already did this year) does not.
LST_EXEMPT_REASONS = ("low_income", "withheld_elsewhere")


class LocalTaxJurisdiction(Base):
    __tablename__ = "local_tax_jurisdictions"

    id = Column(Integer, primary_key=True, index=True)
    # As it prints on the pay stub and the report
    name = Column(String(120), nullable=False)
    state = Column(String(2), nullable=False, index=True)
    # Pennsylvania's six-digit PSD code; another state's own code, or blank
    code = Column(String(20), nullable=True)
    # Who is paid: the earned income tax, and the Local Services Tax where
    # another office collects it (blank: the same one). One vendor can
    # collect for many jurisdictions.
    collector_vendor_id = Column(
        Integer, ForeignKey("vendors.id"), nullable=True, index=True
    )
    lst_collector_vendor_id = Column(
        Integer, ForeignKey("vendors.id"), nullable=True, index=True
    )
    # Blank: the company's Local Income Tax Payable account
    liability_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True)
    # What W-2 Box 20 says when it is not the code (the name where there is
    # no code): "xxxxxx-xx" for an employer that files every location's
    # return with one Pennsylvania collector
    w2_locality = Column(String(20), nullable=True)
    notes = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        UniqueConstraint("name", name="uq_local_tax_jurisdiction_name"),
        UniqueConstraint("state", "code", name="uq_local_tax_jurisdiction_code"),
    )

    rates = relationship(
        "LocalTaxRate",
        back_populates="jurisdiction",
        cascade="all, delete-orphan",
        order_by="LocalTaxRate.effective_date.desc()",
    )
    collector = relationship("Vendor", foreign_keys=[collector_vendor_id])
    lst_collector = relationship("Vendor", foreign_keys=[lst_collector_vendor_id])
    liability_account = relationship("Account", foreign_keys=[liability_account_id])

    @property
    def label(self) -> str:
        return f"{self.name} ({self.code})" if self.code else self.name


class LocalTaxRate(Base):
    __tablename__ = "local_tax_rates"

    id = Column(Integer, primary_key=True, index=True)
    jurisdiction_id = Column(
        Integer,
        ForeignKey("local_tax_jurisdictions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    effective_date = Column(Date, nullable=False)
    # Percents: 1.25 is 1.25%
    resident_rate = Column(Numeric(7, 4), nullable=False, default=0)
    nonresident_rate = Column(Numeric(7, 4), nullable=False, default=0)
    # The Local Services Tax for a whole year; 0 where there is none
    lst_annual = Column(Numeric(15, 2), nullable=False, default=0)
    # The year's pay in the jurisdiction under which an employee with a
    # low-income certificate is exempt from the Local Services Tax, as the
    # jurisdiction sets it. Blank: Pennsylvania's $12,000.
    lst_exempt_under = Column(Numeric(15, 2), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "jurisdiction_id", "effective_date", name="uq_local_tax_rate_date"
        ),
    )

    jurisdiction = relationship("LocalTaxJurisdiction", back_populates="rates")


class PayStubLocalTax(Base):
    __tablename__ = "pay_stub_local_taxes"

    id = Column(Integer, primary_key=True, index=True)
    pay_stub_id = Column(
        Integer,
        ForeignKey("pay_stubs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind = Column(String(3), nullable=False)  # EIT or LST
    # The jurisdiction the tax is owed to: the work location's, or the
    # resident one's for an employee with no work location set
    jurisdiction_id = Column(
        Integer, ForeignKey("local_tax_jurisdictions.id"), nullable=False, index=True
    )
    jurisdiction_name = Column(String(120), nullable=False)
    state = Column(String(2), nullable=False)
    # Both codes and names as they were: a collector's return lists them
    work_jurisdiction_id = Column(
        Integer, ForeignKey("local_tax_jurisdictions.id"), nullable=True
    )
    work_name = Column(String(120), nullable=True)
    work_code = Column(String(20), nullable=True)
    resident_jurisdiction_id = Column(
        Integer, ForeignKey("local_tax_jurisdictions.id"), nullable=True
    )
    resident_name = Column(String(120), nullable=True)
    resident_code = Column(String(20), nullable=True)
    # The local taxable wages (earned income tax rows and LST rows alike)
    wages = Column(Numeric(15, 2), nullable=False, default=0)
    # Earned income tax: both rates looked at, the one used and whose it is
    # ("resident" or "nonresident")
    rate = Column(Numeric(7, 4), nullable=False, default=0)
    rate_basis = Column(String(12), nullable=True)
    resident_rate = Column(Numeric(7, 4), nullable=True)
    nonresident_rate = Column(Numeric(7, 4), nullable=True)
    amount = Column(Numeric(15, 2), nullable=False, default=0)
    # Local Services Tax: the year's amount it was figured from; what an
    # exempt employee's stub left out; and how much of `amount` makes up for
    # shares left out before a low-income exemption ended
    annual_amount = Column(Numeric(15, 2), nullable=True)
    waived_amount = Column(Numeric(15, 2), nullable=False, default=0)
    catch_up_amount = Column(Numeric(15, 2), nullable=False, default=0)
    # The account the pay run credited, set when it is processed
    liability_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True)
    # The vendor bill that pays it to the collector (Make Bill). A void bill
    # counts as none.
    bill_id = Column(
        Integer, ForeignKey("bills.id", ondelete="SET NULL"), nullable=True, index=True
    )

    __table_args__ = (
        UniqueConstraint("pay_stub_id", "kind", name="uq_pay_stub_local_tax_kind"),
    )

    pay_stub = relationship("PayStub", back_populates="local_taxes")
    jurisdiction = relationship("LocalTaxJurisdiction", foreign_keys=[jurisdiction_id])
