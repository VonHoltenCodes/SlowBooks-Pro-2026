"""d1b4f7e2a9c6: the tables a bank feed's statements and check images are
kept in. Walked up, down and up again over a company that already has a
bank account, a stored file of its own and a file a feed kept, on a SQLite
file and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL names a server."""

import sqlalchemy as sa
from alembic import command

from app import db_definitions
from app.models.bank_feed_documents import BankFeedCheckImage, BankFeedStatement
from tests.test_migration_w2_box12_1728 import _cfg
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

PREV = "d1692a5c3e70"
REVISION = "d1b4f7e2a9c6"
TABLES = {"bank_feed_statements", "bank_feed_check_images"}
BOOKS = (
    "INSERT INTO bank_accounts (id, name, is_active) VALUES (1, 'Prairie', {t})",
    "INSERT INTO stored_files (id, kind, original_name, size, from_shared_folder,"
    " missing) VALUES (1, 'attachment', 'receipt.pdf', 3, {f}, {f})",
)
KEPT = (
    "INSERT INTO stored_files (id, kind, original_name, size, from_shared_folder,"
    " missing) VALUES (2, 'bank_statement', 'bank-statement.pdf', 3, {f}, {f})",
    "INSERT INTO bank_feed_statements (id, feed, external_id, external_account_id,"
    " bank_account_id, stored_file_id) VALUES (1, 'ledgersync', 'stmt_FDE_1',"
    " 'acc_FDE_1', 1, 2)",
    "INSERT INTO bank_feed_check_images (id, feed, external_id,"
    " external_account_id, bank_account_id, amount) VALUES (1, 'ledgersync',"
    " 'chk_FDE_1', 'acc_FDE_1', 1, -424.87)",
)


def _there(engine, whole):
    names = set(sa.inspect(engine).get_table_names())
    assert TABLES & names == (TABLES if whole else set())


def _run(engine, statements):
    lit = {
        "t": sa.true().compile(engine).string,
        "f": sa.false().compile(engine).string,
    }
    with engine.begin() as conn:
        for statement in statements:
            conn.execute(sa.text(statement.format(**lit)))


def _walk(url):
    cfg = _cfg(url)
    command.upgrade(cfg, PREV)
    engine = sa.create_engine(url)
    try:
        _run(engine, BOOKS)
        _there(engine, False)
        command.upgrade(cfg, REVISION)
        _there(engine, True)
        for model in (BankFeedStatement, BankFeedCheckImage):
            table = model.__table__
            insp = sa.inspect(engine)
            assert {c["name"] for c in insp.get_columns(table.name)} == set(
                table.columns.keys()
            )
            # once per company: the feed's own id for a document
            assert [
                u["column_names"] for u in insp.get_unique_constraints(table.name)
            ] == [["feed", "external_id"]]
        _run(engine, KEPT)
        with engine.connect() as conn:
            try:
                with conn.begin():
                    conn.execute(
                        sa.text(
                            "INSERT INTO bank_feed_statements (feed, external_id,"
                            " external_account_id) VALUES ('ledgersync',"
                            " 'stmt_FDE_1', 'acc_FDE_1')"
                        )
                    )
            except sa.exc.IntegrityError:
                pass
            else:
                raise AssertionError("a statement was kept twice")
        # going back takes the kept files with the rows that name them, and
        # leaves the company's other files alone
        command.downgrade(cfg, PREV)
        _there(engine, False)
        with engine.connect() as conn:
            kinds = [
                k for (k,) in conn.execute(sa.text("SELECT kind FROM stored_files"))
            ]
        assert kinds == ["attachment"]
        command.upgrade(cfg, "head")
        _there(engine, True)
        with engine.begin() as conn:
            assert conn.execute(sa.text("SELECT name FROM bank_accounts")).scalar() == (
                "Prairie"
            )
            # the views and triggers came back with it
            assert set(db_definitions._installed(conn)) == set(
                db_definitions._statements(engine.dialect.name)
            )
    finally:
        engine.dispose()


def test_up_down_and_up_again(tmp_path):
    _walk("sqlite:///" + (tmp_path / "books.db").as_posix())


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)
