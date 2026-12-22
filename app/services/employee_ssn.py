"""An employee's full Social Security number (#1654).

Fund offices identify a union member by the full number, and year-end wage
forms carry it, so the employee record can hold it. This module is the one
place that reads or writes it:

- It is kept in ``employees.ssn_enc``, encrypted with the payroll key
  (``app.services.encryption``: Fernet under a key derived from
  PAYROLL_ENCRYPTION_SECRET, the scheme a direct-deposit account number
  uses). The column never holds the digits.
- ``employees.ssn_last_four`` is kept in step: saving a full number sets it.
  A record with only the last four works as it always has.
- Everything else shows the last four. The full number leaves this module
  only through ``reveal`` (the employee form's Show button) and
  ``full_ssn_for_document`` (the documents that must carry it), and each of
  those writes an audit row naming who, which employee and why. The row
  never holds the number.
- It is never logged: nothing here formats the number into a message, and a
  refusal names the rule, not the value.
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.services.encryption import decrypt, encrypt

# Why the full number was read, as the caller says: shown on the screen,
# printed on a document, or written into a file.
PURPOSES = ("view", "print", "export")

# The audit row a read writes: table employees, the employee's id, this
# action, and new_values {"field": FIELD_WORDS, "purpose": ..., "employee":
# the employee's name}.
AUDIT_ACTION = "REVEAL"
FIELD_WORDS = "Social Security number"

INVALID_MESSAGE = (
    "A Social Security number is nine digits, like 123-45-6789 (the dashes "
    "are optional). Enter the full number, or only the last four."
)
NEVER_ISSUED_MESSAGE = (
    "That is not a Social Security number the Social Security Administration "
    "issues: none begins with 000, 666 or 900 through 999, has 00 in the "
    "middle, or ends in 0000. Check the employee's card and enter it again."
)
UNREADABLE_MESSAGE = (
    "This employee's full Social Security number can't be read: it was saved "
    "under a payroll key this install no longer has. Enter the number again "
    "to save it under the current key."
)
PURPOSE_MESSAGE = "Say why the number is read: view, print or export."

_DIGITS = re.compile(r"\d{9}")
_SHAPED = re.compile(r"\d{3}-\d{2}-\d{4}")


class SsnUnreadable(Exception):
    """The stored number does not decrypt under the configured payroll keys."""


def normalize(raw: str) -> str:
    """The nine digits of a full Social Security number typed with or
    without dashes (and surrounding spaces), or ValueError with the
    sentence to show. Refuses the numbers the Social Security
    Administration never issues."""
    text = (raw or "").strip()
    if not (_DIGITS.fullmatch(text) or _SHAPED.fullmatch(text)):
        raise ValueError(INVALID_MESSAGE)
    digits = text.replace("-", "")
    area, group, serial = digits[:3], digits[3:5], digits[5:]
    if (
        area == "000"
        or area == "666"
        or area[0] == "9"
        or group == "00"
        or serial == "0000"
    ):
        raise ValueError(NEVER_ISSUED_MESSAGE)
    return digits


def formatted(digits: str) -> str:
    """123456789 as 123-45-6789."""
    return f"{digits[:3]}-{digits[3:5]}-{digits[5:]}"


def masked(last_four: str | None) -> str:
    """What every screen shows: •••-••-1234, or "" with no number on file."""
    return f"•••-••-{last_four}" if last_four else ""


def store(employee, raw: str | None) -> None:
    """Save a full number on the employee (encrypted) and set the last four
    from it; ``None`` or "" clears the full number and leaves the last four
    as it is. ValueError, with the sentence, for a number that is not one."""
    if raw is None or str(raw).strip() == "":
        employee.ssn_enc = None
        return
    digits = normalize(str(raw))
    # the same number sent again changes nothing (a new ciphertext would be
    # logged as a change that was not one)
    if not (employee.ssn_enc and decrypt(employee.ssn_enc) == digits):
        employee.ssn_enc = encrypt(digits)
    employee.ssn_last_four = digits[-4:]


def _read(employee) -> str | None:
    if not employee.ssn_enc:
        return None
    digits = decrypt(employee.ssn_enc)
    if not digits:
        raise SsnUnreadable(UNREADABLE_MESSAGE)
    return digits


def _name(employee) -> str:
    """Whose number it was, as the Audit Log shows it: the row otherwise
    names the employee by record number only."""
    parts = (
        getattr(employee, "first_name", None),
        getattr(employee, "last_name", None),
    )
    return " ".join(p.strip() for p in parts if p and p.strip())


def _audit(db: Session, employee, purpose: str, actor: str | None) -> None:
    from app.services.audit import log_event

    log_event(
        db,
        table_name="employees",
        record_id=employee.id,
        action=AUDIT_ACTION,
        new_values={
            "field": FIELD_WORDS,
            "purpose": purpose,
            "employee": _name(employee),
        },
        changed_fields=None,
        username=actor,
    )


def full_ssn_for_document(
    db: Session, employee, purpose: str, actor: str | None
) -> str | None:
    """The employee's full number as 123-45-6789, for a document that must
    carry it (a fund report, a year-end wage form), with the audit row
    written: who (``actor``, the signed-in username; the session's own when
    None), which employee, and ``purpose`` (view, print or export). The row
    is added to ``db``; the caller commits it with its own work.

    None when no full number is on file (no row: nothing was read).
    ValueError for a purpose not in PURPOSES; SsnUnreadable when the number
    was saved under a payroll key this install no longer has.

    The one function a document calls. The caller decides who may: the
    reveal route allows an administrator signed in, never an API token."""
    if purpose not in PURPOSES:
        raise ValueError(PURPOSE_MESSAGE)
    digits = _read(employee)
    if digits is None:
        return None
    _audit(db, employee, purpose, actor)
    return formatted(digits)
