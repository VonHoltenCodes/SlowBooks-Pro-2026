"""A row read under a lock must be readable on PostgreSQL.

The app locks a row it is about to change (``with_for_update()``) so two
payments on one invoice cannot both pass. PostgreSQL refuses ``FOR UPDATE``
on a query that outer-joins another table ("FOR UPDATE cannot be applied to
the nullable side of an outer join"), and a relationship loaded with
``lazy="joined"`` adds exactly that join to every read of its class. SQLite
ignores the lock, so nothing there shows it: in 2.33.1 the Attn contact was
first mapped that way on invoices, credit memos, estimates and purchase
orders, and every payment and sales receipt on a PostgreSQL server failed.

So: every class the app reads under a lock, found in the source, is
compiled for PostgreSQL as that locked read, and the statement has no outer
join.
"""

import re
from pathlib import Path

from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

import app.models  # noqa: F401  (every model is mapped)
from app.database import Base

ROOT = Path(__file__).resolve().parents[1]

# query(Model) ... .with_for_update( in one statement
LOCKED = re.compile(
    r"\bquery\(\s*([A-Z]\w*)\s*\)(?:(?!\bquery\().){0,600}?\.with_for_update\(", re.S
)


def _locked_classes():
    names = set()
    for path in sorted((ROOT / "app").rglob("*.py")):
        names.update(LOCKED.findall(path.read_text(encoding="utf-8")))
    by_name = {m.class_.__name__: m.class_ for m in Base.registry.mappers}
    missing = sorted(n for n in names if n not in by_name)
    assert not missing, f"locked in the source but not a mapped class: {missing}"
    return {n: by_name[n] for n in sorted(names)}


def _locked_read(model):
    query = Session().query(model).with_for_update()
    return str(query.statement.compile(dialect=postgresql.dialect()))


def test_the_source_scan_finds_the_locked_documents():
    found = _locked_classes()
    for name in ("Invoice", "Bill", "Payment", "CreditMemo", "PurchaseOrder"):
        assert name in found, name


def test_no_locked_read_outer_joins_another_table():
    for name, model in _locked_classes().items():
        sql = _locked_read(model)
        assert "FOR UPDATE" in sql, name
        assert "OUTER JOIN" not in sql, (
            f"{name} is read under a lock, and one of its relationships is "
            f'loaded with an outer join (lazy="joined"): PostgreSQL refuses '
            f"the read. Load it with selectin instead.\n{sql[-400:]}"
        )


def test_the_compiled_read_would_show_a_joined_relationship():
    """The check above can see the fault it guards: a class that does load a
    relationship by an outer join compiles with one."""
    from app.models.attachments import Attachment

    assert "LEFT OUTER JOIN" in _locked_read(Attachment)
