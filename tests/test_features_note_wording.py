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


class _Provider:
    def __init__(self, display_name):
        self.display_name = display_name


@pytest.mark.parametrize(
    "names, links, opening",
    [
        (["Stripe"], 0, "Stripe is connected. While Online Payments is off,"),
        (["Stripe"], 1, "Stripe is connected. 1 open invoice has a pay link;"),
        (
            ["Stripe", "Square"],
            3,
            "Stripe and Square are connected. 3 open invoices have a pay link;",
        ),
    ],
)
def test_online_payments_note_agrees_with_its_count(monkeypatch, names, links, opening):
    # #1648: the providers turned on, and the open invoices with a pay link
    import app.services.payments as payments

    monkeypatch.setattr(
        payments, "enabled_providers", lambda db: [_Provider(n) for n in names]
    )
    monkeypatch.setattr(features, "open_pay_links", lambda db: links)
    note = features._online_payments_note(_Rows())
    assert note.startswith(opening), note
    assert note.endswith("the connection stays as set up.")


def test_no_provider_no_online_payments_note(monkeypatch):
    import app.services.payments as payments

    monkeypatch.setattr(payments, "enabled_providers", lambda db: [])
    assert features._online_payments_note(_Rows()) is None


@pytest.mark.parametrize(
    "archived, lines, opening",
    [
        (1, 0, "1 archived class stays as entered; the reports by class"),
        (1, 4, "1 archived class stays as entered, and every transaction keeps"),
        (2, 4, "2 archived classes stay as entered, and every transaction keeps"),
    ],
)
def test_classes_note_agrees_with_its_count(monkeypatch, archived, lines, opening):
    # #1648: the archived classes, and whether any transaction has a class
    count = archived
    monkeypatch.setattr(features, "_own_classes", lambda db, archived: count)
    note = features._classes_note(_Rows(held=lines))
    assert note.startswith(opening), note
    assert note.endswith(
        "imports go on reading a file's classes, archived ones included."
    )


def test_no_archived_class_no_classes_note(monkeypatch):
    monkeypatch.setattr(features, "_own_classes", lambda db, archived: 0)
    assert features._classes_note(_Rows(held=4)) is None


@pytest.mark.parametrize(
    "held, opening, todo",
    [
        (
            [(1, "class besides Uncategorized is active", "", "archive {them} here")],
            "Classes stays on while 1 class besides Uncategorized is active:",
            "Archive it here first.",
        ),
        (
            [
                (
                    3,
                    "class besides Uncategorized is active",
                    "classes besides Uncategorized are active",
                    "archive {them} here",
                )
            ],
            "Classes stays on while 3 classes besides Uncategorized are active:",
            "Archive them here first.",
        ),
        (
            [(1, "bank rule", "bank rules", "the bank rules")],
            "Classes stays on while 1 bank rule names a class:",
            "Clear the class on the bank rules first.",
        ),
        (
            [(2, "bank rule", "bank rules", "the bank rules")],
            "Classes stays on while 2 bank rules name a class:",
            "Clear the class on the bank rules first.",
        ),
        (
            [
                (1, "bank rule", "bank rules", "the bank rules"),
                (
                    2,
                    "recurring invoice",
                    "recurring invoices",
                    "the recurring invoices",
                ),
            ],
            "Classes stays on while 1 bank rule and 2 recurring invoices name a class:",
            "Clear the class on the bank rules and the recurring invoices first.",
        ),
    ],
)
def test_classes_refusal_agrees_with_its_counts(monkeypatch, held, opening, todo):
    monkeypatch.setattr(features, "classes_in_use", lambda db: held)
    said = features._classes_refusal(_Rows(), {})
    assert said.startswith(opening), said
    assert said.endswith(todo), said
