# ============================================================================
# Employee number (2.33.1) — the company's own number for an employee.
#
# Typed by the company: SlowBooks Pro never makes one up, never numbers
# employees in turn, and never takes one from the Social Security number.
# Letters, digits and dashes, up to 20 characters, trimmed; blank is none.
# Unique among employees when given, compared without regard to case (the
# database holds that too: uq_employees_employee_number_lower).
#
# A typed number shaped like a full Social Security number (nine digits, or
# 3-2-4 with dashes) is refused: the SSN has its own box, kept encrypted and
# masked (app.services.employee_ssn), and this field is plain text every
# role, the AI assistant and an API token can read. A refusal never repeats
# what was typed.
# ============================================================================

from __future__ import annotations

import re

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.payroll import Employee

MAX_LENGTH = 20
_SHAPE = re.compile(r"[A-Za-z0-9-]+")
_SSN_SHAPED = re.compile(r"\d{9}|\d{3}-\d{2}-\d{4}")

SSN_REFUSAL = (
    "A Social Security number does not go in the employee number field. "
    "The employee number is your company's own number for the employee; "
    "enter the Social Security number in its own box, where it is kept "
    "encrypted."
)
SHAPE_REFUSAL = (
    "An employee number is letters, digits and dashes, up to "
    f"{MAX_LENGTH} characters, like 1042 or SHOP-07."
)


def normalize(raw) -> str | None:
    """The number to save: trimmed, None when blank. ValueError (its
    sentence) when it is not one, or looks like a Social Security number."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError(SHAPE_REFUSAL)
    text = raw.strip()
    if not text:
        return None
    if _SSN_SHAPED.fullmatch(text):
        raise ValueError(SSN_REFUSAL)
    if len(text) > MAX_LENGTH or not _SHAPE.fullmatch(text):
        raise ValueError(SHAPE_REFUSAL)
    return text


def find(db: Session, number: str | None) -> Employee | None:
    """The employee with this number, any case; None for a blank one."""
    text = (number or "").strip()
    if not text:
        return None
    return (
        db.query(Employee)
        .filter(func.lower(Employee.employee_number) == text.lower())
        .first()
    )


def taken_by(db: Session, number: str | None, emp_id: int | None = None):
    """Another employee that already has this number, or None."""
    other = find(db, number)
    if other is None or (emp_id is not None and other.id == emp_id):
        return None
    return other


def taken_message(number: str, other: Employee):
    """The refusal for a number in use, naming who has it (the number and
    the name are data, shown as they are)."""
    from app.services.terminology import said

    name = " ".join(f"{other.first_name or ''} {other.last_name or ''}".split())
    return said(
        "Employee number {} is already used by {}. Each employee number "
        "belongs to one employee; enter another.",
        number,
        name or f"employee #{other.id}",
    )
