"""Column types shared by more than one model."""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import DateTime, Numeric
from sqlalchemy.types import TypeDecorator


class DocumentTaxRate(TypeDecorator):
    """A document's tax rate: a fraction to six places (8.875% is 0.08875),
    stored as Numeric(7, 6).

    The column is NOT NULL with a server default of 0 (7e2a47052486), and
    an empty rate means no tax both ways (#1366):

    - Read: an empty rate reads back as 0, so every reader (the response
      schemas, the totals, the prints, the reports and exports, an edit or
      a posting) gets a number. A database whose migrations have not run
      yet can still hold a NULL, and one such row must not break a list.
    - Write: an empty rate the app hands over (an API client's null on an
      edit, an importer's missing rate) is stored as 0, not refused by
      the NOT NULL. A raw SQL insert that names NULL is still refused by
      the database; one that leaves the column out gets the server
      default.
    """

    impl = Numeric(7, 6)
    cache_ok = True

    def process_result_value(self, value, dialect):
        return Decimal("0") if value is None else value

    def process_bind_param(self, value, dialect):
        return Decimal("0") if value is None else value


def utc_now_naive() -> datetime:
    """Now, in UTC, with no zone: what a ``UtcNaive`` column holds."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class UtcNaive(TypeDecorator):
    """A time column that has no zone and holds UTC.

    Five columns were made without a zone (an API token's and a user's
    ``created_at``, ``last_used_at`` and ``last_login_at``, and a request
    key's ``created_at``), and the app reads them as UTC. A company file
    keeps what it is given. PostgreSQL does not: handed a time with its
    zone, it stores the server's local time in such a column, so on a server
    set to another zone "Last login" and "Last used" read hours off. This
    type takes the zone off in UTC before the database sees the value, on a
    write and in a comparison alike, so every database stores the same
    thing. The schema is unchanged: it is a plain timestamp column.

    Every other time column carries its zone and needs none of this.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is not None:
            return value.astimezone(timezone.utc).replace(tzinfo=None)
        return value
