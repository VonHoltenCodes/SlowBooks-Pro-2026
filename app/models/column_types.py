"""Column types shared by more than one model."""

from decimal import Decimal

from sqlalchemy import Numeric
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
