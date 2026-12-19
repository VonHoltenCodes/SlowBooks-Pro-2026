"""The sentence under a Features switch agrees with its count.

Each note is said for one record and for several ("1 estimate stays ...
and shows again", "2 estimates stay ... and show again"), and a list of
budget years reads as a list ("2026 and 2027").
"""

import pytest

from app.services import features


class _Rows:
    """Answers the counts and rows a note asks its session for."""

    def __init__(self, count=0, held=0, rows=()):
        self._count, self._held, self._rows = count, held, rows
        self._filtered = False

    def query(self, *_):
        return _Rows(self._count, self._held, self._rows)

    def filter(self, *_):
        self._filtered = True
        return self

    def distinct(self):
        return self

    def count(self):
        return self._held if self._filtered else self._count

    def __iter__(self):
        return iter(self._rows)


@pytest.mark.parametrize(
    "count, opening",
    [
        (1, "1 estimate stays as entered and shows again when"),
        (2, "2 estimates stay as entered and show again when"),
    ],
)
def test_estimates_note_agrees_with_its_count(count, opening):
    assert features._estimates_note(_Rows(count)).startswith(opening)


@pytest.mark.parametrize(
    "count, held, opening",
    [
        (1, 0, "1 purchase order stays as entered and shows again when"),
        (1, 1, "1 purchase order (1 still open) stays as entered and shows again"),
        (3, 2, "3 purchase orders (2 still open) stay as entered and show again"),
    ],
)
def test_purchase_orders_note_agrees_with_its_count(count, held, opening):
    assert features._purchase_orders_note(_Rows(count, held)).startswith(opening)


@pytest.mark.parametrize(
    "years, named",
    [
        ([2026], "2026"),
        ([2027, 2026], "2026 and 2027"),
        ([2027, 2025, 2026], "2025, 2026 and 2027"),
    ],
)
def test_budget_years_read_as_a_list(years, named):
    note = features._budgets_note(_Rows(rows=[(y,) for y in years]))
    assert note.startswith(f"The budgets for {named} stay as entered and show again")


def test_no_records_no_note():
    assert features._estimates_note(_Rows()) is None
    assert features._purchase_orders_note(_Rows()) is None
    assert features._budgets_note(_Rows()) is None
