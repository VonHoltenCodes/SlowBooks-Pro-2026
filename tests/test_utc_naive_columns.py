"""The five time columns with no zone hold UTC on every database.

A company file keeps what it is given; PostgreSQL turns a time with a zone
into the server's local time before storing it in a column that has none.
"""

from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.models.api_tokens import ApiToken
from app.models.column_types import UtcNaive
from app.models.request_keys import RequestKey
from app.models.users import User
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

NOON_UTC = datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc)
NOON_ELSEWHERE = NOON_UTC.astimezone(timezone(timedelta(hours=5, minutes=30)))


def _table():
    return sa.Table(
        "stamps",
        sa.MetaData(),
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("at", UtcNaive),
        prefixes=["TEMPORARY"],
    )


def _round_trip(engine):
    table = _table()
    with engine.connect() as conn:
        table.create(conn)
        conn.execute(
            table.insert(), [{"at": NOON_UTC}, {"at": NOON_ELSEWHERE}, {"at": None}]
        )
        stored = [row.at for row in conn.execute(table.select().order_by(table.c.id))]
        found = conn.execute(
            sa.select(sa.func.count())
            .select_from(table)
            .where(table.c.at <= NOON_ELSEWHERE)
        ).scalar()
        conn.rollback()
    return stored, found


def test_the_columns_are_the_ones_the_app_reads_as_utc():
    have = {
        f"{model.__tablename__}.{column.name}"
        for model in (ApiToken, User, RequestKey)
        for column in model.__table__.columns
        if isinstance(column.type, UtcNaive)
    }
    assert have == {
        "api_tokens.created_at",
        "api_tokens.last_used_at",
        "users.created_at",
        "users.last_login_at",
        "request_keys.created_at",
    }


def test_a_time_with_any_zone_is_stored_as_utc_in_a_company_file():
    engine = sa.create_engine("sqlite://")
    try:
        stored, found = _round_trip(engine)
    finally:
        engine.dispose()
    assert stored == [NOON_UTC.replace(tzinfo=None)] * 2 + [None]
    assert found == 2


def test_the_same_on_a_postgresql_server_in_another_zone(postgres_url):  # noqa: F811
    engine = sa.create_engine(
        postgres_url, connect_args={"options": "-c timezone=Asia/Kolkata"}
    )
    try:
        with engine.connect() as conn:
            assert conn.execute(sa.text("SHOW TIME ZONE")).scalar() == "Asia/Kolkata"
        stored, found = _round_trip(engine)
    finally:
        engine.dispose()
    assert stored == [NOON_UTC.replace(tzinfo=None)] * 2 + [None]
    assert found == 2


def test_a_request_key_is_stamped_in_utc_by_the_app(db_session: Session):
    row = RequestKey(route="POST /api/payments", key="k", payload_hash="h")
    db_session.add(row)
    db_session.flush()
    db_session.refresh(row)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    assert row.created_at.tzinfo is None
    assert abs((now - row.created_at).total_seconds()) < 300
