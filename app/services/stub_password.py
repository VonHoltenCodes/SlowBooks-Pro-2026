"""The password that locks an emailed pay stub (#1950).

Two rules, chosen per employee on the employee's record:

- "default", the company-wide rule: the first four letters of the
  employee's last name, in lower case, followed by the last four digits of
  the Social Security number. ``RULE_WORDS`` says it for the administrator
  and ``EMPLOYEE_HINT[DEFAULT]`` for the employee; the email carries the
  hint, never the password.
- "own": a password an administrator set for that employee, kept encrypted
  with the payroll key in ``employees.stub_password_enc`` (the scheme a
  full Social Security number uses, app.services.encryption).

This module is the one place that forms or reads either password. The
value goes to ``app.services.pdf_lock.lock_pdf`` and nowhere else: it is
never logged, never put in a message, an audit row, an email or an API
answer, and a refusal names the rule, not the value. The last four digits
are read from ``employees.ssn_last_four``, the column every screen shows;
the full number (``ssn_enc``) is never read here.

How the letters of a last name are taken (``name_letters``):

- Only letters count. Spaces, hyphens, apostrophes, periods and digits are
  skipped: O'Brien gives obri, St. John gives stjo, Smith-Jones gives smit.
- Lower case.
- An accented letter counts as the plain letter: é as e, ñ as n, ü as u.
  The few Latin letters that have no accent to drop are written the usual
  plain way: ø as o, ł as l, đ and ð as d, ß as ss, æ as ae, œ as oe,
  þ as th, ı as i.
- A last name with fewer than four letters uses the letters it has.
- A last name with a letter from another alphabet (Cyrillic, Greek, Han
  and so on) has no default password: which keys the employee would press
  could not be said in a sentence, so the employee is skipped with a
  sentence asking for a password of their own. So is a last name with no
  letters at all.
"""

from __future__ import annotations

import re
import unicodedata

from app.services.encryption import decrypt, encrypt

DEFAULT = "default"
OWN = "own"
MODES = (DEFAULT, OWN)

LETTERS = 4
DIGITS = 4

# For the administrator: Settings and the Email stubs dialog.
RULE_WORDS = (
    "The first four letters of the employee's last name, in lower case, "
    "followed by the last four digits of their Social Security number."
)
RULE_DETAILS = (
    "Only letters count: spaces, hyphens and apostrophes are left out, and an "
    "accented letter is typed without its accent (é as e, ñ as n). A last name "
    "shorter than four letters uses the letters it has."
)
OWN_WORDS = "A password set for this employee on the employee's record."

# For the employee: the sentence the email carries ({{ password_hint }}).
EMPLOYEE_HINT = {
    DEFAULT: (
        "The password is the first four letters of your last name, in lower "
        "case, followed by the last four digits of your Social Security "
        "number. Leave out spaces, hyphens and apostrophes, and type accented "
        "letters without the accent. If your last name has fewer than four "
        "letters, use all of them."
    ),
    OWN: "The password is the pay stub password your employer gave you.",
}

# Why an employee is skipped, as the list after a send says it.
NO_SSN = "no Social Security number on file, which the usual password needs"
NO_LETTERS = (
    "the last name has no letters, so the usual password can't be formed; set "
    "a password for this employee on the employee's record"
)
OTHER_ALPHABET = (
    "the last name has letters outside A to Z, so the usual password can't be "
    "formed; set a password for this employee on the employee's record"
)
NO_OWN_PASSWORD = (
    "the employee's record says to use a password of their own, and none is set"
)
OWN_UNREADABLE = (
    "this employee's pay stub password can't be read: it was saved under a "
    "payroll key this install no longer has; set it again on the employee's record"
)

OWN_MIN = 8
OWN_MAX = 64
OWN_INVALID = (
    f"A pay stub password is {OWN_MIN} to {OWN_MAX} characters: letters, digits "
    "and the symbols on a US keyboard, with no space at the start or the end."
)
OWN_NEEDED = (
    "Enter the pay stub password for this employee, or choose the usual "
    "password rule."
)
MODE_INVALID = "The pay stub password rule is default or own."

# Latin letters with no accent to drop, as they are usually typed plain.
_PLAIN = {
    "ß": "ss",
    "æ": "ae",
    "œ": "oe",
    "ø": "o",
    "đ": "d",
    "ð": "d",
    "ł": "l",
    "þ": "th",
    "ı": "i",
}
_PRINTABLE = re.compile(r"[\x20-\x7e]+")
_FOUR_DIGITS = re.compile(r"\d{4}")


class NoPassword(Exception):
    """No password can be formed or read for this employee. ``reason`` is
    the sentence for the list; it never holds a name's letters or a digit."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def name_letters(last_name: str | None) -> str | None:
    """The letters of a last name as the employee types them: lower-case a
    to z, in order, everything else skipped. None when the name has a
    letter from another alphabet (see the module note)."""
    out: list[str] = []
    for ch in last_name or "":
        low = ch.lower()
        for piece in low:
            if piece in _PLAIN:
                out.append(_PLAIN[piece])
                continue
            for part in unicodedata.normalize("NFKD", piece):
                if unicodedata.combining(part):
                    continue
                if "a" <= part <= "z":
                    out.append(part)
                elif part.isalpha():
                    return None
    return "".join(out)


def mode_of(employee) -> str:
    mode = getattr(employee, "stub_password_mode", None) or DEFAULT
    return mode if mode in MODES else DEFAULT


def _default_password(employee) -> str:
    letters = name_letters(getattr(employee, "last_name", None))
    if letters is None:
        raise NoPassword(OTHER_ALPHABET)
    if not letters:
        raise NoPassword(NO_LETTERS)
    last_four = (getattr(employee, "ssn_last_four", None) or "").strip()
    if not _FOUR_DIGITS.fullmatch(last_four):
        raise NoPassword(NO_SSN)
    return letters[:LETTERS] + last_four[-DIGITS:]


def _own_password(employee) -> str:
    stored = getattr(employee, "stub_password_enc", None)
    if not stored:
        raise NoPassword(NO_OWN_PASSWORD)
    value = decrypt(stored)
    if not value:
        raise NoPassword(OWN_UNREADABLE)
    return value


def password_for(employee) -> str:
    """The password that locks this employee's stub, by the rule on the
    employee's record. NoPassword, with the sentence, when there is none.
    For pdf_lock only: the caller never stores, logs or answers it."""
    if mode_of(employee) == OWN:
        return _own_password(employee)
    return _default_password(employee)


def why_no_password(employee) -> str | None:
    """The sentence password_for would refuse with, or None when a
    password can be formed. Holds nothing of the password."""
    try:
        password_for(employee)
    except NoPassword as e:
        return e.reason
    return None


def check_own(raw) -> str:
    """A password an administrator typed for one employee, as it will be
    kept; ValueError with the sentence (never the value) when it can't be
    used. Printable ASCII only, so every PDF reader takes it as typed."""
    if not isinstance(raw, str):
        raise ValueError(OWN_INVALID)
    if (
        not (OWN_MIN <= len(raw) <= OWN_MAX)
        or raw != raw.strip()
        or not _PRINTABLE.fullmatch(raw)
    ):
        raise ValueError(OWN_INVALID)
    return raw


def apply(employee, mode=None, password=None, password_given: bool = False) -> None:
    """Set the rule and, for "own", the password on an employee record.

    ``mode`` None leaves the rule as it is. ``password_given`` says the
    request carried a password: a value replaces the stored one; "" or None
    keeps it when one is on file. Choosing the default rule clears a stored
    password. ValueError, with the sentence, for a rule that is not one, a
    password that can't be used, or "own" with no password on file or sent.
    """
    if mode is not None and mode not in MODES:
        raise ValueError(MODE_INVALID)
    new_mode = mode or mode_of(employee)
    if new_mode == DEFAULT:
        if password_given and password:
            raise ValueError(
                "A pay stub password is kept only with the rule set to own. "
                "Choose that rule, or leave the password out."
            )
        employee.stub_password_mode = DEFAULT
        employee.stub_password_enc = None
        return
    if password_given and password:
        value = check_own(password)
        # the same password sent again changes nothing (a new ciphertext
        # would be logged as a change that was not one)
        stored = employee.stub_password_enc
        if not (stored and decrypt(stored) == value):
            employee.stub_password_enc = encrypt(value)
    elif not employee.stub_password_enc:
        raise ValueError(OWN_NEEDED)
    employee.stub_password_mode = OWN
