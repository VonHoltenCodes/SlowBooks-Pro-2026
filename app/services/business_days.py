"""Business days: a weekday that is not a federal holiday's observed day, nor
a day the company says its bank was closed.

A holiday on a Sunday is observed the Monday after, and one on a Saturday the
Friday before. Many banks open on that Friday, so ``Calendar.friday_note``
says when a date counted from here skipped one.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from typing import Iterable, Optional

DAY = timedelta(days=1)


def _nth(year: int, month: int, weekday: int, n: int) -> date:
    """The nth Monday (0) to Sunday (6) of a month; the last for -1."""
    if n < 0:
        last = date(year + month // 12, month % 12 + 1, 1) - DAY
        return last - DAY * ((last.weekday() - weekday) % 7)
    first = date(year, month, 1)
    return first + DAY * ((weekday - first.weekday()) % 7 + 7 * (n - 1))


def _holidays(year: int) -> list[date]:
    """The eleven federal holidays, on their own days."""
    return [
        date(year, 1, 1),  # New Year's Day
        _nth(year, 1, 0, 3),  # Birthday of Martin Luther King, Jr.
        _nth(year, 2, 0, 3),  # Washington's Birthday
        _nth(year, 5, 0, -1),  # Memorial Day
        date(year, 6, 19),  # Juneteenth
        date(year, 7, 4),  # Independence Day
        _nth(year, 9, 0, 1),  # Labor Day
        _nth(year, 10, 0, 2),  # Columbus Day
        date(year, 11, 11),  # Veterans Day
        _nth(year, 11, 3, 4),  # Thanksgiving Day
        date(year, 12, 25),  # Christmas Day
    ]


def _observed(day: date) -> date:
    return {5: day - DAY, 6: day + DAY}.get(day.weekday(), day)


@lru_cache(maxsize=64)
def federal_holidays(year: int) -> frozenset[date]:
    """The days they are observed on in a year; a New Year's Day on a
    Saturday is observed on the last day of the year before."""
    days = {_observed(d) for y in (year, year + 1) for d in _holidays(y)}
    return frozenset(d for d in days if d.year == year)


@dataclass(frozen=True)
class Calendar:
    # days this company's bank was closed besides those
    closed: frozenset[date] = frozenset()

    @classmethod
    def of(cls, closed: Iterable[date] = ()) -> "Calendar":
        return cls(frozenset(closed))

    def is_open(self, day: date) -> bool:
        return (
            day.weekday() < 5
            and day not in federal_holidays(day.year)
            and day not in self.closed
        )

    def next_after(self, day: date) -> date:
        """The next business day after a day."""
        day += DAY
        while not self.is_open(day):
            day += DAY
        return day

    def before(self, day: date, count: int) -> date:
        """The day ``count`` business days before a day."""
        while count:
            day -= DAY
            count -= self.is_open(day)
        return day

    def friday_note(self, start: date, due: date) -> Optional[date]:
        """A Friday between two days counted as a holiday because the holiday
        is that Saturday."""
        day = start + DAY
        while day < due:
            if (
                day.weekday() == 4
                and day not in self.closed
                and day in federal_holidays(day.year)
                and day + DAY in _holidays((day + DAY).year)
            ):
                return day
            day += DAY
        return None
