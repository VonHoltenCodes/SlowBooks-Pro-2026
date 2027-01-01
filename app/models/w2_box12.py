# ============================================================================
# W-2 box 12 amounts entered by hand (#1924): one amount for an employee, a
# year and a box 12 code. Most box 12 amounts are the year's benefit lines
# (app/services/w2_box12.py); code TT, qualified overtime, is not one of
# those: only part of overtime pay counts, and the pay stubs cannot say which
# part, so whoever runs payroll works it out and enters it. Reported only:
# nothing here changes a wage, a tax or a journal entry.
# ============================================================================

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import relationship

from app.database import Base


class W2Box12Amount(Base):
    """The amount a W-2 reports under `code` in box 12 for the employee and
    the year. A row at zero says there is none to report (the W-2 prints
    nothing for it); no row says nobody has entered one."""

    __tablename__ = "w2_box12_amounts"
    __table_args__ = (
        UniqueConstraint(
            "employee_id", "year", "code", name="uq_w2_box12_amount_emp_year_code"
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(
        Integer, ForeignKey("employees.id"), nullable=False, index=True
    )
    year = Column(Integer, nullable=False)
    code = Column(String(2), nullable=False)
    amount = Column(Numeric(15, 2), nullable=False, default=0)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    employee = relationship("Employee")
