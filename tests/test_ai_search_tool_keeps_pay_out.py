"""What the AI question tool reads from the journal goes to the AI provider
the company chose: a reader without payroll access, whoever asked. A labor
or time-off entry is given without the employee's name, and is not found by
the words of its description, where the name is."""

from datetime import date

from app.models.transactions import Transaction
from app.services.ai_tools import search_transactions

NAME = "Zebulon Quillhaven"


def _entries(db):
    rows = [
        Transaction(
            date=date(2026, 12, 1),
            description=f"PTO revaluation — {NAME} — Vacation",
            reference="PTO-REVAL-1",
            source_type="pto",
        ),
        Transaction(
            date=date(2026, 12, 2),
            description=f"Job cost — {NAME}: 8.00 cost hrs",
            reference="JC-7",
            source_type="job_cost",
        ),
        Transaction(
            date=date(2026, 12, 3),
            description="Office rent, December",
            reference="RENT-12",
            source_type="manual",
        ),
    ]
    db.add_all(rows)
    db.commit()


def test_a_time_off_or_labor_entry_is_given_without_the_name(db_session):
    _entries(db_session)
    out = search_transactions(db_session, start_date="2026-12-01")
    assert out["count"] == 3
    words = [r["description"] for r in out["results"]]
    assert all(NAME not in w for w in words), words
    assert "PTO revaluation — Vacation" in words
    assert "Office rent, December" in words


def test_the_name_does_not_find_the_entry(db_session):
    _entries(db_session)
    assert search_transactions(db_session, description="Quillhaven")["count"] == 0
    assert search_transactions(db_session, description="PTO revaluation")["count"] == 0


def test_an_ordinary_entry_is_found_as_before(db_session):
    _entries(db_session)
    by_words = search_transactions(db_session, description="rent")
    assert [r["description"] for r in by_words["results"]] == ["Office rent, December"]
    # a reference still finds its entry, pay text or not, name removed
    by_ref = search_transactions(db_session, description="PTO-REVAL")
    assert [r["description"] for r in by_ref["results"]] == [
        "PTO revaluation — Vacation"
    ]
