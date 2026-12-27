"""Books an older build wrote, for a test: their stored figures can be off."""

from contextlib import contextmanager

from app import db_definitions, db_triggers


@contextmanager
def triggers_off(session):
    """Inside the block the database keeps no stored figure (#1843): what the
    test writes to `amount_paid`, `balance_due` and the rest stands. The
    triggers are back after it, and act on the rows touched from then on."""
    session.flush()
    connection = session.connection()
    for kind, name in db_triggers.statements("sqlite"):
        connection.exec_driver_sql(f"DROP {kind} {name}")
    yield
    session.flush()
    db_definitions.install(session.connection())
