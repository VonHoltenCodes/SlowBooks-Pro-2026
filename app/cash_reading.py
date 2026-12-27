"""The one place the cash basis is read (#1843, stage three).

`transaction_lines` holds the books. What they say on the cash basis is
`sbp_cash_ledger` (app/db_definitions.py): the same columns, worked out from
the same documents. A statement run with `ledger_basis="cash"`
(cash_basis.reading) reads that instead of the table, wherever it names it:
an ORM query, a relationship it loads, or SQL written by hand. So a report is
written once, against TransactionLine, and the basis is a word it passes.

Working the reading out costs seconds on a very large book, and a report asks
several questions of it. The first of them keeps the answer in a temporary
table of its own connection, and the rest read that, until something is
written or the transaction ends."""

from __future__ import annotations

import logging
import re

from sqlalchemy import event
from sqlalchemy.engine import Engine

log = logging.getLogger(__name__)

LEDGER = "sbp_cash_ledger"
_TABLE = re.compile(r"\btransaction_lines\b")
# what changes nothing the reading is worked out from
_READS = re.compile(
    r"\s*(SELECT|WITH|PRAGMA|EXPLAIN|SHOW|SET|SAVEPOINT|RELEASE)\b", re.IGNORECASE
)
_ASKS = re.compile(r"\s*(SELECT|WITH)\b", re.IGNORECASE)
_KEPT = "cash_reading"  # Connection.info: the temporary table that is current
_NUMBER = "cash_reading_number"


def _kept(conn, cursor) -> str:
    """The name to read: this transaction's copy, made now when there is
    none."""
    name = conn.info.get(_KEPT)
    if name:
        return name
    postgresql = conn.dialect.name == "postgresql"
    raw = cursor.connection
    if postgresql and getattr(raw, "autocommit", False):
        return LEDGER  # no transaction for a copy to last through
    number = conn.info.get(_NUMBER, 0) + 1
    conn.info[_NUMBER] = number
    name = f"sbp_cash_now_{number}"
    own = raw.cursor()
    try:
        if postgresql:
            own.execute("SET LOCAL jit = off")  # as db_definitions.before_reading
            own.execute(
                f"CREATE TEMPORARY TABLE {name} ON COMMIT DROP AS "
                f"SELECT * FROM {LEDGER}"
            )
        else:
            try:
                own.execute(f"DROP TABLE IF EXISTS temp.sbp_cash_now_{number - 1}")
            except Exception:  # still being read; it goes with the connection
                log.debug("an earlier copy of the cash reading is in use")
            own.execute(f"CREATE TEMPORARY TABLE {name} AS SELECT * FROM {LEDGER}")
    finally:
        own.close()
    conn.info[_KEPT] = name
    return name


def _forget(conn, *_args) -> None:
    conn.info.pop(_KEPT, None)


def register(option: str, cash: str) -> None:
    """Read the cash basis for every statement whose execution options say
    `option` is `cash`."""

    @event.listens_for(Engine, "before_cursor_execute", retval=True)
    def _read(conn, cursor, statement, parameters, context, executemany):
        if context is not None and context.execution_options.get(option) == cash:
            # only what reads: a statement that writes ledger lines is
            # never pointed at the reading, whatever options it carries
            if _ASKS.match(statement) and _TABLE.search(statement):
                statement = _TABLE.sub(_kept(conn, cursor), statement)
        elif _KEPT in conn.info and not _READS.match(statement):
            _forget(conn)
        return statement, parameters

    event.listen(Engine, "commit", _forget)
    event.listen(Engine, "rollback", _forget)
