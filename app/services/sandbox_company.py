"""The developer sandbox as a company (#1792): made the way + New Company and
the sample company are, filled from app/seed/sandbox_books.py, and put back
to its starting state on request.

The reset replaces a company, so it asks the books themselves. The list's
mark (companies.json, or the companies table's description) puts the button
on the page; the mark inside the company, which only the build writes, is
what lets the reset go on. A company without it is refused, whatever the
list says.

There are two kinds (#1897), each a company of its own: the first sandbox,
and a Construction company's (app/seed/sandbox_construction.py). The mark
says which, so a reset builds again the books the company had.
"""

import logging
import os
import sqlite3
import threading
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.seed import sandbox_construction
from app.seed.sandbox_books import SANDBOX_KEY, build
from app.services import company_service as companies

logger = logging.getLogger(__name__)

SANDBOX_NAME = "Developer sandbox: Example Property Services"
SANDBOX_DATABASE_NAME = "developer_sandbox"
CONSTRUCTION_NAME = "Developer sandbox: Example Builders"
CONSTRUCTION_DATABASE_NAME = "developer_sandbox_construction"


@dataclass(frozen=True)
class Kind:
    """One kind of sandbox: what `kind` names it in the API, the company it
    makes, and what enters its books."""

    key: str
    name: str
    database_name: str
    build: Callable[[Session], dict]


DEFAULT_KIND = "general"
KINDS = {
    DEFAULT_KIND: Kind(DEFAULT_KIND, SANDBOX_NAME, SANDBOX_DATABASE_NAME, build),
    "construction": Kind(
        "construction",
        CONSTRUCTION_NAME,
        CONSTRUCTION_DATABASE_NAME,
        sandbox_construction.build,
    ),
}

NOT_LISTED = "That company is not in this list."
NOT_A_SANDBOX = "That company is not a developer sandbox. Only a sandbox can be reset."
ENCRYPTED = (
    "This sandbox's file is encrypted, so it cannot be read for a reset. "
    "Turn its encryption off to reset it, or make a new sandbox. Nothing "
    "was changed."
)
IS_OPEN = (
    "This sandbox is the company this server or window has open. Open another "
    "company, then reset the sandbox from its Company Files page."
)
IN_USE = (
    "The sandbox is in use. Close it everywhere it is open, then reset it "
    "again. Nothing was changed."
)
NOT_THAT_KIND = (
    "That sandbox is of another kind than the one named. Leave the kind out "
    "to reset it as the kind it is. Nothing was changed."
)
NOT_BUILT = (
    "The sandbox's books could not be built. Check the logs for details. "
    "Nothing was changed."
)

# one reset at a time: two would build into the same temporary name
_resetting = threading.Lock()


def kind_refusal(kind: str | None) -> str | None:
    """Why this is not a kind of sandbox, or None. Empty means the default."""
    if not kind or kind in KINDS:
        return None
    return "kind must be one of: " + ", ".join(sorted(KINDS))


def kind_of(mark: str) -> str:
    """The kind of the sandbox whose books carry this mark. The first
    sandbox's mark is its version alone; any other names its kind first."""
    named = str(mark).split("-", 1)[0]
    return named if named in KINDS else DEFAULT_KIND


def _made(result: dict, kind: str, **more) -> dict:
    """What making or resetting one answers. The kind is said for every
    kind but the first, whose answer is what it always was."""
    out = {**result, "sandbox": True, **more}
    if kind != DEFAULT_KIND:
        out["kind"] = kind
    return out


def _fill(url: str, kind: str = DEFAULT_KIND) -> dict:
    """Enter the sandbox's books into the new company at ``url``."""
    engine = create_engine(url, hide_parameters=True)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _quick(dbapi_conn, _record):
            # some 500 commits, into a file that is thrown away if this
            # fails: waiting for the disk at each is minutes on Windows
            dbapi_conn.execute("PRAGMA synchronous=OFF")

    try:
        with Session(engine, autoflush=False) as session:
            return KINDS[kind].build(session)
    finally:
        engine.dispose()


def create_sandbox_company(db: Session, kind: str | None = None) -> dict:
    """A new developer sandbox in a company of its own; a second of its kind
    is numbered. ``kind`` left out is the first sandbox; "construction" is
    the Construction company's. The company this request works in is never
    opened."""
    refused = kind_refusal(kind)
    if refused:
        return _refused(refused)
    kind = kind or DEFAULT_KIND
    wanted = KINDS[kind]
    if companies._is_sqlite():
        name, filename, path = companies._free_file_name(wanted.name)
        result = companies.manifest_create_company(name, sandbox=True)
        if not result.get("success"):
            return result
        try:
            made = _fill("sqlite:///" + path.as_posix(), kind)
        except Exception:
            logger.exception("Failed to build the sandbox books in %s", filename)
            companies._unmake_company_file(filename, path)
            return {"success": False, "error": NOT_BUILT}
        return _made(result, kind, made=made)

    name, database_name = companies._free_database_name(
        db, wanted.name, wanted.database_name
    )
    result = companies.create_company(
        db, name, database_name, companies.SANDBOX_DESCRIPTION
    )
    if not result.get("success"):
        return result
    try:
        made = _fill(companies.get_company_db_url(database_name), kind)
    except Exception:
        logger.exception("Failed to build the sandbox books in %s", database_name)
        _forget_database(db, database_name)
        return {"success": False, "error": NOT_BUILT}
    return _made({**result, "name": name}, kind, made=made)


def reset_sandbox_company(db: Session, company: str, kind: str | None = None) -> dict:
    """Put a sandbox back to its starting state: its books are built again
    beside it and then take its place, so a build that fails changes
    nothing. ``company`` is its file, or its database on a PostgreSQL
    server. Everything entered in it goes, its sign-ins and API tokens too.

    The books built are the kind the sandbox's own mark says it is.
    ``kind`` need not be given; when it is, a sandbox of another kind is
    refused, so a program cannot reset one sandbox thinking it the other."""
    refused = kind_refusal(kind)
    if refused:
        return _refused(refused)
    with _resetting:
        if companies._is_sqlite():
            return _reset_file(company, kind)
        return _reset_database(db, company, kind)


def _refused(sentence: str) -> dict:
    return {"success": False, "error": sentence}


# -- a company file ----------------------------------------------------------


def _file_mark(path: Path) -> str | None:
    """The mark, read from the file as it lies, never changing it. A file
    that cannot be read (encrypted, damaged) is not taken for a sandbox."""
    from app.services.company_file import readonly_uri

    try:
        with closing(sqlite3.connect(readonly_uri(path.resolve()), uri=True)) as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = ?", (SANDBOX_KEY,)
            ).fetchone()
    except sqlite3.Error:
        return None
    return (row[0] if row else None) or None


def _reset_file(filename: str, asked: str | None = None) -> dict:
    from app.database import drop_company_engines, started_company_file
    from app.services.company_file import is_encrypted_file

    entry = next(
        (
            c
            for c in companies._read_manifest()["companies"]
            if c.get("file") == filename
        ),
        None,
    )
    # from here on the file is named by the company list's own entry, never
    # by the words of the request
    listed = entry["file"] if entry else None
    path = companies.company_db_path(listed) if listed else None
    if path is None or not path.exists():
        return _refused(NOT_LISTED)
    mark = _file_mark(path)
    if mark is None:
        # the list's word is not taken for the mark, only for the sentence:
        # a sandbox encrypted since it was made is refused for that reason
        if entry.get("sandbox") and is_encrypted_file(path):
            return _refused(ENCRYPTED)
        return _refused(NOT_A_SANDBOX)
    kind = kind_of(mark)
    if asked and asked != kind:
        return _refused(NOT_THAT_KIND)
    if filename in (companies._current_company_file(), started_company_file()):
        return _refused(IS_OPEN)

    # not a name the company list would take for a company
    fresh = path.with_name(path.name + ".rebuild")
    url = "sqlite:///" + fresh.as_posix()
    try:
        fresh.unlink(missing_ok=True)
        companies._init_company_db(url, company_name=entry.get("name"))
        made = _fill(url, kind)
    except Exception:
        logger.exception("Failed to rebuild the sandbox %s", filename)
        _remove(fresh)
        return _refused(NOT_BUILT)

    drop_company_engines([filename])
    try:
        # the old file's journal must not be read into the new one
        _fold_journal(path)
        os.replace(fresh, path)
    except (OSError, sqlite3.Error):
        # Windows keeps a file another program has open
        logger.exception("Could not replace the sandbox %s", filename)
        _remove(fresh)
        return _refused(IN_USE)
    return _made(
        {"success": True, "name": entry.get("name"), "file": filename},
        kind,
        made=made,
    )


def _fold_journal(path: Path) -> None:
    """Leave no -wal or -shm beside ``path``. Switching the journal off
    needs the file to itself, so one still open elsewhere is an error."""
    with closing(sqlite3.connect(path, timeout=2)) as conn:
        mode = conn.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
    if mode != "delete":
        raise sqlite3.OperationalError("the sandbox is open elsewhere")


def _remove(path: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            Path(str(path) + suffix).unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not remove %s%s", path.name, suffix)


# -- a PostgreSQL database ---------------------------------------------------


def _database_mark(database_name: str) -> str | None:
    from app.services.settings_service import get_setting_raw

    engine = create_engine(
        companies.get_company_db_url(database_name), hide_parameters=True
    )
    try:
        with Session(engine) as session:
            return get_setting_raw(session, SANDBOX_KEY) or None
    except SQLAlchemyError:
        return None
    finally:
        engine.dispose()


def _on_server(*statements: tuple[str, tuple[str, ...]]) -> None:
    """Run ``(sql with {} for each name, names)`` outside a transaction, as
    creating, dropping and renaming a database must be."""
    engine = create_engine(
        companies._base_url() + "postgres", isolation_level="AUTOCOMMIT"
    )
    try:
        with engine.connect() as conn:
            quote = conn.dialect.identifier_preparer.quote
            for sql, names in statements:
                conn.exec_driver_sql(sql.format(*(quote(n) for n in names)))
    finally:
        engine.dispose()


def _forget_database(db: Session, database_name: str) -> None:
    """Take back a new sandbox whose books could not be filled in."""
    from app.models.companies import Company

    db.query(Company).filter(Company.database_name == database_name).delete()
    db.commit()
    try:
        _on_server(("DROP DATABASE IF EXISTS {}", (database_name,)))
    except SQLAlchemyError:
        logger.exception("Could not remove the database %s", database_name)


def _reset_database(db: Session, database_name: str, asked: str | None = None) -> dict:
    from app.models.companies import Company

    row = db.query(Company).filter(Company.database_name == database_name).first()
    if row is None or not companies._VALID_DB_NAME.fullmatch(database_name):
        return _refused(NOT_LISTED)
    mark = _database_mark(database_name)
    if mark is None:
        return _refused(NOT_A_SANDBOX)
    kind = kind_of(mark)
    if asked and asked != kind:
        return _refused(NOT_THAT_KIND)
    if database_name == companies._current_database_name():
        return _refused(IS_OPEN)

    fresh = database_name[:50] + "_rebuild"
    clear = ("DROP DATABASE IF EXISTS {}", (fresh,))
    try:
        _on_server(clear, ("CREATE DATABASE {}", (fresh,)))
        url = companies.get_company_db_url(fresh)
        companies._init_company_db(url, company_name=row.name)
        made = _fill(url, kind)
    except Exception:
        logger.exception("Failed to rebuild the sandbox %s", database_name)
        try:
            _on_server(clear)
        except SQLAlchemyError:
            logger.exception("Could not remove the database %s", fresh)
        return _refused(NOT_BUILT)
    try:
        # refused by PostgreSQL while another server has it open
        _on_server(("DROP DATABASE {}", (database_name,)))
    except SQLAlchemyError:
        logger.exception("Could not replace the sandbox %s", database_name)
        _on_server(clear)
        return _refused(IN_USE)
    _on_server(("ALTER DATABASE {} RENAME TO {}", (fresh, database_name)))
    return _made(
        {"success": True, "name": row.name, "database_name": database_name},
        kind,
        made=made,
    )
