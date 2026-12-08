"""Column types shared by more than one model."""

from decimal import Decimal

from sqlalchemy import Numeric
from sqlalchemy.types import TypeDecorator


class DocumentTaxRate(TypeDecorator):
    """A document's tax rate: a fraction to six places (8.875% is 0.08875),
    stored as Numeric(7, 6).

    The column is nullable with a default of 0, and the app always writes a
    number, but a row written to the database by hand can leave it NULL.
    An empty rate reads back as 0 (no tax), so every reader (the response
    schemas, the totals, the prints, the reports and exports, an edit or a
    posting) gets a number and one such row cannot break a list (#1366).
    Writes are unchanged and the stored schema is the same Numeric(7, 6),
    so no migration goes with it.
    """

    impl = Numeric(7, 6)
    cache_ok = True

    def process_result_value(self, value, dialect):
        return Decimal("0") if value is None else value
