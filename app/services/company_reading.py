# ============================================================================
# Reading another company file, and only reading it (#1983).
#
# A combined report has a column for each company an install keeps. The
# company in hand is read through the request's own session; every other
# one is opened here, to read:
#
# - the file is opened read-only by SQLite itself (``mode=ro``), so a
#   statement that would write is refused by the database, not by a promise;
# - nothing is brought up to date because a report read it: no migration, no
#   ``create_all``, no start-up job, no repair. A file this build cannot read
#   as it lies is left out, with one sentence saying why;
# - the engine lasts as long as the read and is then closed.
#
# Not ``immutable``: someone may be working in that company on the same
# server, and a reader must see what they have written since the last
# checkpoint. (SQLite may make the file's empty -wal and -shm files beside
# it to read a file kept in WAL mode; the company file itself is not
# written.)
#
# Which companies a person may read is not decided here: see
# app/services/combined_reports.py.
# ============================================================================

import logging
from contextlib import contextmanager

logger = logging.getLogger(__name__)

NOT_ON_THE_LIST = "That company is not on this install's company list."
NOT_THIS_VERSION = (
    "This company file has not been opened by this version of SlowBooks Pro "
    "yet, so the report did not read it. Open the company once, then run the "
    "report again. The file was left as it is."
)
OWN_KEY = (
    "This company file is encrypted under a key of its own, so it cannot be "
    "read from another company."
)
UNREADABLE = "This company file could not be read just now."


class LeftOut(Exception):
    """A company file that is not read now. ``exc.sentence`` says why, in
    one of this module's sentences or one of the app's own about a file."""

    def __init__(self, sentence: str):
        super().__init__(sentence)
        self.sentence = sentence


def _engine(filename: str):
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool

    from app.services import company_file, company_service, served_companies

    safe = company_service.safe_company_filename(filename or "")
    if safe is None or not served_companies.is_served(safe):
        raise LeftOut(NOT_ON_THE_LIST)
    path = company_service.company_db_path(safe)
    if path is None or not path.exists():
        raise LeftOut(served_companies.MISSING)
    key = None
    if company_file.is_encrypted_file(path):
        if not company_file.available():
            raise LeftOut(company_file.UNAVAILABLE_MESSAGE)
        from app.services import firm_window

        key = firm_window.key_for(safe)
        if key is None:
            raise LeftOut(OWN_KEY)
    # the one SQLite library this process opens company files with
    module = company_file.sqlite_module()
    uri = company_file.readonly_uri(path.resolve(), immutable=False)

    def connect():
        conn = module.connect(uri, uri=True, check_same_thread=False)
        if key is not None:
            try:
                company_file._apply_key(conn, key)
            except Exception:
                conn.close()
                raise
        return conn

    kwargs = dict(creator=connect, poolclass=NullPool, hide_parameters=True)
    if module.__name__ != "sqlite3":
        kwargs["module"] = module
    return create_engine("sqlite://", **kwargs)


def _refusal(engine) -> str | None:
    """The sentence when this build does not read the file as it lies: from
    a newer build, from before the oldest this build opens, not yet brought
    to this build's schema, or with another build's views."""
    from app import db_definitions
    from app.services import migration_floor

    with engine.connect() as conn:
        revisions = migration_floor.revisions_of(conn)
        refused = migration_floor.refusal(revisions)
        if refused:
            return refused
        # no alembic_version at all is a database this build made whole
        if revisions and set(revisions) != set(migration_floor.heads()):
            return NOT_THIS_VERSION
        raw = conn.connection.dbapi_connection
        if not db_definitions.file_is_this_builds(raw):
            return NOT_THIS_VERSION
    return None


@contextmanager
def read_only(filename: str):
    """A session that reads another company file on this install's list,
    read-only. Raises LeftOut, with the sentence, for a file that is not
    read now; nothing has been written to it either way."""
    from sqlalchemy.orm import Session

    from app.services import company_file

    engine = _engine(filename)
    try:
        try:
            refused = _refusal(engine)
        except company_file.CompanyFileLocked as exc:
            raise LeftOut(OWN_KEY) from exc
        except Exception as exc:
            logger.warning(
                "could not read %s for a report: %s", filename, type(exc).__name__
            )
            raise LeftOut(UNREADABLE) from exc
        if refused:
            raise LeftOut(refused)
        # a plain Session: CompanySession would follow the request's company
        db = Session(bind=engine, autoflush=False)
        try:
            yield db
        finally:
            db.close()
    finally:
        engine.dispose()
