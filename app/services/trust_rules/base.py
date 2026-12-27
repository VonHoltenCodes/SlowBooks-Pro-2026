"""What a state's trust account rule is made of (#1696). See __init__.py."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Callable, Optional

from app.services.business_days import Calendar

# What an item says about itself. Only the first four are still to do.
#   late   past its due date
#   hold   money to be held where it is
#   due    has a due date ahead
#   todo   something to enter or to do, with no date to count from
#   past   done, but not when or how the rule says
#   note   for reading
KINDS = ("late", "hold", "due", "todo", "past", "note")
OPEN = frozenset({"late", "hold", "due", "todo"})


@dataclass(frozen=True)
class Item:
    """One due date or warning: a sentence, and the subsection it is from."""

    kind: str
    text: str
    cite: str
    due: Optional[date] = None

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "text": self.text,
            "cite": self.cite,
            "due": self.due.isoformat() if self.due else None,
        }


@dataclass(frozen=True)
class Context:
    """The day it is, and which days the bank is open."""

    today: date
    days: Calendar


@dataclass(frozen=True)
class Record:
    """A record the rule requires, as a printed page. ``build(db, ask)`` is a
    report of the shape app/services/brokerage_reports.py describes; ``takes``
    names what the page asks for: "account", "period", "as_of", "numbers"."""

    key: str
    title: str
    cite: str
    takes: tuple[str, ...]
    build: Callable


@dataclass(frozen=True)
class StateRule:
    code: str
    name: str
    citation: str
    effective: date
    # one sentence: who answers for the account, whatever this page says
    responsible: str
    records: tuple[Record, ...]
    # (what to keep, the subsection) that no program can keep for them
    checklist: tuple[tuple[str, str], ...]
    # what the brokerage's own money is kept there for: the words on its
    # journal entry, and the rule's limit on it in a sentence
    own_purpose: str
    own_note: str
    # (deal, ctx) -> items; (deal, ctx) -> sentences for the Pay Out form
    deal_items: Callable
    pay_notes: Callable
    # (db, trust account row, ctx) -> items; -> a row for each month
    account_items: Callable
    months: Callable

    @property
    def heading(self) -> str:
        on = self.effective
        return (
            f"{self.name}, {self.citation}, as amended effective "
            f"{on:%B} {on.day}, {on.year}"
        )
