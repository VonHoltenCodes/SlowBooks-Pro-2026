"""The words job labor is written in, and what of them a reader without
payroll access is given (2.34.1).

An employee's pay is an administrator's (``may_run_payroll`` in
``app.routes._roles``, the check ``/api/employees`` blanks pay by). Time
posted to a job is costed at the employee's rate, so a labor line that
names the employee beside its hours and amount says the rate, whether or
not the rate is written out. Two rules follow, and every reader of a job
cost line or of a copy of its text goes through this module for them:

* A new labor line says the hours and not the rate (``hours_text``). The
  rate stays in the line's own ``rate`` column.
* A reader without payroll access reads labor without the employee's
  name and without the rate (``without_pay``), and a time-off bank's
  journal entries without the name. Lines posted before
  2.34.1 keep the rate in their stored text, in the ledger memos copied
  from it and in the audit log's snapshots: nothing stored is rewritten,
  the text is cleaned as it is read.

Who is reading: ``get_db`` asks ``may_run_payroll(request)`` once and
stamps the answer on the request's Session (``stamp_reader``), the way it
stamps the acting username. Every reader has the Session, the ledger's
shared ones (a job's transactions, the cost tree, the Profit & Loss
detail) with no request in reach included, and asks ``withheld_from(db)``
or ``for_reader(db, ...)``. A Session made outside a request has no stamp
and reads everything.
"""

from __future__ import annotations

import re
from typing import Any

UNNAMED = "Labor"
# On a request's Session.info: True when its reader has no payroll access.
INFO_KEY = "labor_pay_withheld"

# The words that mark a labor line's text, in any of the forms below.
LABOR_MARKS = (
    "cost hrs",
    "Labor burden",
    "Employer payroll taxes — ",
    "PTO accrual — ",
    "PTO taken — ",
    "PTO request cancelled — ",
    "PTO revaluation — ",
    "PTO carryover forfeiture — ",
)

# "Ann Crew: 11.00 cost hrs", with " @ 40.0000" after it on a line posted
# before 2.34.1; a ledger copy may be cut short inside the rate.
_HOURS = re.compile(
    r"(?P<lead>\s*)[^:\n]+?(?P<hours>: -?[\d.,]+ cost hrs)(?: @ ?[\d.,]*)?"
)
# "Labor burden 20% — Ann Crew", and a pay run's own burden on the job:
# "Employer payroll taxes — Ann Crew" and, for a benefit the employer pays,
# "Labor burden: Health (HLTH) — Ann Crew"
_BURDEN = re.compile(
    r"(?P<burden>Labor burden -?[\d.]+%|Labor burden: [^\n]*"
    r"|Employer payroll taxes) — [^\n]*"
)
# A time-off bank's journal entries: "PTO accrual — Ann Crew — Vacation".
# Their dollars are the hours at the employee's pay rate.
_PTO = re.compile(
    r"(?P<what>PTO (?:accrual|taken|request cancelled|revaluation"
    r"|carryover forfeiture)) — [^\n]+? — (?P<policy>[^\n]+)"
)
# A posted time entry's own memo: "Labor — Ann Crew — 2026-07-11"
_MEMO = re.compile(r"\bLabor — [^\n]+? — (?P<date>\d{4}-\d{2}-\d{2})")


def hours_text(name: str, hours) -> str:
    """A posted time entry's labor line: who and how many cost hours."""
    return f"{name}: {hours} cost hrs"


def without_pay(text: str | None) -> str | None:
    """The text as a reader without payroll access is given it: a labor
    line, its burden line and a posted time entry's memo without the
    employee's name, and no rate. Any other text comes back unchanged."""
    if not text or not isinstance(text, str):
        return text
    if "cost hrs" in text:
        text = _HOURS.sub(lambda m: f"{m['lead']}{UNNAMED}{m['hours']}", text)
    if "Labor burden" in text or "Employer payroll taxes" in text:
        text = _BURDEN.sub(lambda m: m["burden"], text)
    if "Labor — " in text:
        text = _MEMO.sub(lambda m: f"Labor — {m['date']}", text)
    if "PTO " in text:
        text = _PTO.sub(lambda m: f"{m['what']} — {m['policy']}", text)
    return text


def burden_text(what: str, name) -> str:
    """A pay run's burden line for a benefit the employer pays, on the job
    the employee worked: marked as burden, so it reads without the name
    for a reader without payroll access."""
    return f"Labor burden: {what} — {name}"


def without_name(text: str | None, name: str | None) -> str | None:
    """The text of a line that names an employee by its ``employee_id``,
    with the employee's name taken out wherever the line's writer put it."""
    text = without_pay(text)
    name = (name or "").strip()
    if not text or not name or name not in text:
        return text
    text = text.replace(f" — {name}", "").replace(f"{name}: ", f"{UNNAMED}: ")
    return text.replace(name, UNNAMED)


def without_pay_deep(value: Any) -> Any:
    """``without_pay`` over every text in an answer made of dicts and
    lists (a job's transactions, its cost tree, a report's rows)."""
    if isinstance(value, str):
        return without_pay(value)
    if isinstance(value, dict):
        return {k: without_pay_deep(v) for k, v in value.items()}
    if isinstance(value, list):
        return [without_pay_deep(v) for v in value]
    if isinstance(value, tuple):
        return tuple(without_pay_deep(v) for v in value)
    return value


def stamp_reader(db, request) -> None:
    """Note on the request's Session whether its reader is without payroll
    access. A request whose role cannot be read is treated as without."""
    try:
        from app.routes._roles import may_run_payroll

        withheld = not may_run_payroll(request)
    except Exception:
        withheld = True
    db.info[INFO_KEY] = withheld


def withheld_from(db) -> bool:
    """Whether this Session's request is a reader without payroll access."""
    info = getattr(db, "info", None)
    return bool(info and info.get(INFO_KEY))


def for_reader(db, text):
    """The text as this Session's reader is given it."""
    return without_pay(text) if withheld_from(db) else text


def answer_for_reader(db, value: Any) -> Any:
    """A whole answer (dicts and lists) as this Session's reader is given
    it."""
    return without_pay_deep(value) if withheld_from(db) else value
