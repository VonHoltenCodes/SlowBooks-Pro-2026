# ============================================================================
# Multi-Company Service — create/switch company databases
# Feature 16: Most invasive change — routes to correct database
#
# Two modes, selected by DATABASE_URL:
#
#   PostgreSQL (Docker / server installs): each company is a separate
#   database on the same Postgres server, registered in the master DB's
#   `companies` table. Unchanged behavior.
#
#   SQLite (native desktop installs): each company is a separate .db file
#   under <data dir>/companies/, tracked in a small JSON manifest
#   (<data dir>/companies.json) that also remembers the last company
#   opened. The manifest lives outside any single company's database on
#   purpose — the app must know which database to open *before* it can
#   open one. Switching companies happens by relaunching the desktop app
#   (the launcher shows a company picker before the server starts), the
#   same way QuickBooks Desktop switches company files.
# ============================================================================

import json
import logging
import os
import re
import secrets
import sys
import time
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import DATABASE_URL
from app.services.terminology import said

logger = logging.getLogger(__name__)

# Strict pattern for Postgres database names: alphanumeric, underscores,
# hyphens only. Applied with re.fullmatch (no ^...$) so a trailing "\n" can't
# slip past -- Python's `$` matches just before a final newline.
_VALID_DB_NAME = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]{0,62}")

# Strict allow-list for company .db filenames. Same trust-boundary shape as
# backup_service._BACKUP_STEM_RE: safe character class, known extension,
# NO path separators, NO ".." — validated before any path is constructed.
_COMPANY_FILENAME_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}\.db")

INVALID_FILE_NAME = (
    "Invalid file name. Use only letters, numbers, underscores, and hyphens."
)

# The sample company (#684): Henry Brown's Auto Body Shop, IRS Publication
# 583. The picker names the file a sample; the books carry the business's
# own name. A server (Postgres) install marks the row by its description.
SAMPLE_COMPANY_NAME = "Sample: Henry Brown's Auto Body Shop"
SAMPLE_BOOKS_NAME = "Henry Brown's Auto Body Shop"
SAMPLE_DATABASE_NAME = "sample_henry_brown"
SAMPLE_DESCRIPTION = "Sample company: IRS Publication 583, to try the app with"
# The developer sandbox (#1792), marked the same two ways; its books carry
# a mark of their own as well (app/services/sandbox_company.py).
SANDBOX_DESCRIPTION = "Developer sandbox: made-up books, to build a program with"


def _is_sqlite() -> bool:
    return DATABASE_URL.startswith("sqlite")


# ---------------------------------------------------------------------------
# Desktop (SQLite) mode — file-per-company + JSON manifest
# ---------------------------------------------------------------------------


def data_dir() -> Path:
    """Root data directory for a desktop install.

    The desktop launcher sets SLOWBOOKS_DATA_DIR explicitly; the fallbacks
    match the launcher's own defaults so both always agree.
    """
    override = os.environ.get("SLOWBOOKS_DATA_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "SlowBooksPro" / "data"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "SlowBooksPro" / "data"
    return Path.home() / ".slowbookspro" / "data"


def companies_dir() -> Path:
    return data_dir() / "companies"


def manifest_path() -> Path:
    return data_dir() / "companies.json"


def safe_company_filename(filename: str) -> str | None:
    """Return a safe basename for a company .db file, or None if invalid.

    Mirrors backup_service._safe_backup_filename(): os.path.basename() strips
    any directory component (a sanitizer static analyzers recognize), reject
    if that changed the value, then enforce the strict regex / length /
    leading-dot rules. Only after this may the value touch a filesystem path.
    """
    if not filename or len(filename) > 255:
        return None
    base = os.path.basename(filename)
    if base != filename:
        return None
    if base.startswith(".") or ".." in base:
        return None
    if not _COMPANY_FILENAME_RE.fullmatch(base):
        return None
    return base


def company_filename_for(name: str) -> str | None:
    """Derive a safe .db filename from a user-supplied company name.

    "Acme Consulting, LLC" → "acme-consulting-llc.db". Returns None when
    nothing safe remains (e.g. a name with no letters or digits).
    """
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    if not slug:
        return None
    return safe_company_filename(slug[:63].rstrip("-") + ".db")


def company_db_path(filename: str) -> Path | None:
    """Absolute path for a validated company filename, or None if invalid."""
    safe = safe_company_filename(filename)
    if safe is None:
        return None
    return companies_dir() / safe


_warned_missing_manifest = False


def warn_if_manifest_missing() -> str | None:
    """Log (once) when the desktop manifest is absent.

    The launcher writes companies.json under data_dir(); a wrong
    SLOWBOOKS_DATA_DIR (a typo, a stale value from another install) makes
    GET /api/companies answer `[]` while every ledger endpoint keeps
    serving the file DATABASE_URL points at, so the symptom is "my
    companies vanished" with nothing in the log. Called at startup and on
    the company list. Returns the message it logged, for the caller."""
    global _warned_missing_manifest
    if not _is_sqlite():
        return None
    path = manifest_path()
    if path.exists():
        return None
    override = os.environ.get("SLOWBOOKS_DATA_DIR")
    message = (
        f"Company manifest not found at {path}"
        + (f" (SLOWBOOKS_DATA_DIR={override})" if override else "")
        + "; the company list will be empty until a company is created or "
        "the data directory points at the existing one"
    )
    if not _warned_missing_manifest:
        _warned_missing_manifest = True
        logger.warning(message)
    return message


def _read_manifest() -> dict:
    path = manifest_path()
    if not path.exists():
        warn_if_manifest_missing()
        return {"companies": [], "last_opened": None}
    try:
        # utf-8-sig: a manifest saved by Notepad or PowerShell carries a BOM
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        logger.exception("Could not read company manifest %s", path)
        return {"companies": [], "last_opened": None}
    if not isinstance(data, dict):
        return {"companies": [], "last_opened": None}
    data.setdefault("companies", [])
    data.setdefault("last_opened", None)
    return data


class ManifestUnreadable(Exception):
    """There is a company list, and it cannot be read as one."""


def read_manifest_strict() -> dict | None:
    """The company list for a caller that must not take a list it cannot
    read for an empty one (the backups before an automatic update, #1991):
    None when there is no list file; ManifestUnreadable when there is one
    and it cannot be opened, is not JSON, or is not a list of companies.
    _read_manifest answers everyone else, as before."""
    path = manifest_path()
    try:
        if not os.path.lexists(path):
            return None
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ManifestUnreadable(type(exc).__name__) from None
    companies = data.get("companies") if isinstance(data, dict) else None
    if not isinstance(companies, list) or not all(
        isinstance(c, dict) for c in companies
    ):
        raise ManifestUnreadable("not a list of companies")
    data.setdefault("last_opened", None)
    return data


_REPLACE_TRIES = 10
_REPLACE_WAIT_SECONDS = 0.1


def _write_manifest(data: dict) -> None:
    """Written to a file beside the list and moved into place, so a reader
    never sees half of it and a stop part-way leaves the old list. Windows
    refuses the move while another program has the list open: it is tried
    again for about a second, and after that the list is written in place,
    as it always was, so a save never fails for it."""
    data_dir().mkdir(parents=True, exist_ok=True)
    path = manifest_path()
    text = json.dumps(data, indent=2) + "\n"
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        with open(tmp, "x", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        for attempt in range(_REPLACE_TRIES):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == _REPLACE_TRIES - 1:
                    break
                time.sleep(_REPLACE_WAIT_SECONDS)
        path.write_text(text, encoding="utf-8")
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def _current_company_file() -> str | None:
    """Basename of the SQLite file the running app is connected to, if any:
    on a Server Edition server, the company this request works in (#358)."""
    from app.database import another_company_url

    url = another_company_url() or DATABASE_URL
    if not url.startswith("sqlite:///"):
        return None
    raw = url[len("sqlite:///") :]
    if not raw or raw == ":memory:":
        return None
    return os.path.basename(raw)


def by_name(rows: list[dict]) -> list[dict]:
    """A company list as people read it (#1384): by name, A to Z, case
    ignored, rows of the same name kept in the order they came. Every list
    of companies shown (the company picker, the Companies page, the sign-in
    screen and the topbar switch) comes through here. It orders only what is
    shown: the manifest keeps its own order, and which company opens at
    start is last_opened's, never the list's."""
    return sorted(rows, key=lambda r: (r.get("name") or "").casefold())


def first_listed_file() -> str | None:
    """The company file the manifest names first, in the order the
    companies were added: the one a start with no last_opened opens, as
    before the shown lists were put in name order (#1384)."""
    for entry in _read_manifest()["companies"]:
        safe = safe_company_filename(entry.get("file") or "")
        if safe:
            return safe
    return None


def manifest_list_companies() -> list[dict]:
    current = _current_company_file()
    companies = []
    for c in _read_manifest()["companies"]:
        filename = c.get("file", "")
        is_current = bool(filename) and filename == current
        entry = {
            "name": c.get("name", ""),
            "file": filename,
            "is_current": is_current,
            "sample": bool(c.get("sample")),
            # its file is gone from the company folder (#1054): deleted by
            # hand, so the picker offers Remove from list
            "missing": not is_current and _file_missing(filename),
        }
        if c.get("sandbox"):  # a developer sandbox (#1792)
            entry["sandbox"] = True
        note = None if is_current else _below_floor_note(filename)
        if note:
            entry["note"] = note
        companies.append(entry)
    return by_name(companies)


def _file_missing(filename: str) -> bool:
    """True when the list names a company whose file is not in the company
    folder: deleted or moved by hand (#1054), or a name no company file can
    have."""
    path = company_db_path(filename) if filename else None
    return path is None or not path.exists()


MISSING_NOT_LISTED = "That company is not on the list."
MISSING_FILE_PRESENT = (
    "That company's file is still in the company folder, so it stays on "
    "the list. Open it to work in it."
)


def remove_missing_from_list(filename: str) -> dict:
    """Take a company whose file is missing off the companies list (#1054).

    Only the list's entry goes: nothing in the data folder is touched, and a
    company whose file is still there is refused, so this can never stand in
    for deleting a company. When it was the last company opened, the list
    remembers the first one left instead."""
    if not any(c.get("file") == filename for c in _read_manifest()["companies"]):
        return {"success": False, "error": MISSING_NOT_LISTED}
    if not _file_missing(filename):
        return {"success": False, "error": MISSING_FILE_PRESENT}
    _drop_manifest_entry(filename)
    return {"success": True}


def _below_floor_note(filename: str) -> str | None:
    """The sentence the picker shows under a company file from before
    2.29.0 (#769), which this build does not open. Read as the file lies;
    None for every other file, and for one that cannot be read here (an
    encrypted file: opening it says the same, once it is unlocked)."""
    path = company_db_path(filename) if filename else None
    if path is None or not path.exists():
        return None
    try:
        from app.services.migration_floor import file_refusal

        # a plain file only: an encrypted one says so when it is opened; a
        # file a newer SlowBooks Pro last opened is said the same way (W-186)
        return file_refusal(path, resolve_key=False)
    except Exception:
        logger.exception("Could not read the migration state of %s", filename)
        return None


def sync_manifest_name(company_name: str | None) -> bool:
    """Make the manifest entry for the running company file carry the
    company_name the books display.

    A company has two names: the manifest's (what the picker and
    GET /api/companies show, and what a client's is_current safety check
    reads) and settings.company_name (what every screen and every printed
    document shows). They were independently writable, so first-run setup
    typed into a populated file renamed the books to another company while
    the manifest — and the harness guard reading it — still said the old
    name (2.9.0 gate, skytech). Settings is authoritative for display;
    this keeps the manifest equal to it. Returns True when it changed."""
    if not _is_sqlite():
        return False
    name = (company_name or "").strip()
    current = _current_company_file()
    if not name or not current:
        return False
    other = company_name_taken_by(name, exclude_file=current)
    if other:
        # Never emit a duplicate: two files with one name make is_current —
        # the only signal a client has for which company it reached —
        # ambiguous, and a harness guard matching on the name passed
        # against the wrong file (2.9.0 gate, round 4). Creation already
        # refuses the collision; reconciliation must not sneak past it.
        logger.warning(
            "Not renaming manifest entry %s to %r: %s already uses that name",
            current,
            name,
            other,
        )
        return False
    manifest = _read_manifest()
    changed = False
    for entry in manifest["companies"]:
        if entry.get("sample") and name == SAMPLE_BOOKS_NAME:
            # A sample's file is named "Sample: …" on the picker while its
            # books carry the business's own name (#684); the two differ
            # on purpose until someone renames the books.
            continue
        if entry.get("file") == current and entry.get("name") != name:
            entry["name"] = name
            changed = True
    if changed:
        _write_manifest(manifest)
    return changed


def current_manifest_name() -> str | None:
    """The name the manifest (the company picker) gives the file this app
    is serving, or None. SQLite mode only."""
    if not _is_sqlite():
        return None
    current = _current_company_file()
    if not current:
        return None
    for entry in _read_manifest()["companies"]:
        if entry.get("file") == current:
            return (entry.get("name") or "").strip() or None
    return None


def company_name_taken_by(name: str, exclude_file: str | None = None) -> str | None:
    """The manifest file (other than ``exclude_file``) that already carries
    ``name`` — by the same rule creation uses (the derived filename) or a
    case-insensitive name match — or None. SQLite mode only."""
    if not _is_sqlite():
        return None
    name = (name or "").strip()
    if not name:
        return None
    wanted_file = company_filename_for(name)
    for entry in _read_manifest()["companies"]:
        file = entry.get("file") or ""
        if exclude_file and file == exclude_file:
            continue
        if (entry.get("name") or "").strip().lower() == name.lower():
            return file
        if wanted_file and file == wanted_file:
            return file
    return None


def get_last_opened() -> str | None:
    last = _read_manifest().get("last_opened")
    return safe_company_filename(last) if last else None


def set_last_opened(filename: str) -> None:
    safe = safe_company_filename(filename)
    if safe is None:
        return
    manifest = _read_manifest()
    manifest["last_opened"] = safe
    _write_manifest(manifest)


def _alembic_config(url: str | None = None):
    """Alembic's configuration for this build's migrations, pointed at the
    database at ``url`` when one is given."""
    from alembic.config import Config

    root = Path(__file__).resolve().parent.parent.parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    if url:
        # migrations/env.py gives this attribute precedence over the
        # process's DATABASE_URL, so we can migrate a database other than
        # the active one.
        cfg.attributes["database_url"] = url
    return cfg


def _migrate_to_head(url: str) -> None:
    """Run every migration on the database at ``url`` (`alembic upgrade
    head`): the slow part of making a company."""
    from alembic import command

    from app.services import migration_lock

    # one at a time in this process: two at once cross over (migration_lock)
    with migration_lock.one_at_a_time():
        command.upgrade(_alembic_config(url), "head")


def _init_company_db(url: str, company_name: str | None = None) -> None:
    """Bring a brand-new company database to the current schema and seed it.

    Runs `alembic upgrade head` (so the file is version-stamped and future
    upgrades apply cleanly — deliberately NOT Base.metadata.create_all),
    then seeds the Chart of Accounts, matching what the Docker entrypoint
    does on first run. A new company FILE of this install starts instead as
    a copy of the blank file the install's first new company left, already
    at head (app/services/blank_company.py), and is seeded the same; where
    that cannot be done the migrations run as they always did.

    ``company_name`` — the name typed in the New Company dialog — is written
    into the new books, so first-run setup opens with it filled in rather
    than blank (explore 2.17.3, macbase1 F3), and the sign-in screen and
    status bar can name the company before anyone has signed in.
    """
    # migrations/env.py imports app.database, which creates its engine at
    # import time from DATABASE_URL. In the launcher process that var may
    # be unset, and the Postgres fallback would try to import psycopg2 —
    # which the frozen desktop bundle deliberately doesn't ship. Make sure
    # a first import binds to this SQLite URL instead. (Migrations
    # themselves use cfg.attributes, which takes precedence.)
    os.environ.setdefault("DATABASE_URL", url)

    from app.services import blank_company

    if not blank_company.start(url):
        _migrate_to_head(url)

    from app.models.accounts import Account, AccountType
    from app.models.settings import Settings
    from app.seed.chart_of_accounts import CHART_OF_ACCOUNTS
    from app.services import close_backup

    engine = create_engine(url, hide_parameters=True)
    try:
        with Session(engine) as session:
            name = (company_name or "").strip()
            if (
                name
                and session.query(Settings)
                .filter(Settings.key == "company_name")
                .first()
                is None
            ):
                session.add(Settings(key="company_name", value=name))
                session.commit()
            if session.query(Account).count() == 0:
                close_backup.start_on(session)  # a backup at each close (#1708)
                for entry in CHART_OF_ACCOUNTS:
                    session.add(
                        Account(
                            name=entry["name"],
                            account_number=entry["account_number"],
                            account_type=AccountType(entry["account_type"]),
                            bank_kind=entry.get("bank_kind"),
                            detail_type=entry.get("detail_type"),
                            is_system=True,
                        )
                    )
                session.flush()
                from app.seed.fixed_assets import ensure_default_asset_type

                ensure_default_asset_type(session)
                from app.services.payment_terms import ensure_seeded

                ensure_seeded(session)
                session.commit()
    finally:
        engine.dispose()


def _set_company_type(url: str, company_type: str | None) -> None:
    """Give the new company at ``url`` the type chosen for it, as Settings
    would (#1705). The default type is what a new company already is."""
    from app.services import company_type as types

    if not company_type or company_type == types.DEFAULT_COMPANY_TYPE:
        return
    engine = create_engine(url, hide_parameters=True)
    try:
        with Session(engine) as session:
            types.give(session, company_type)
            session.commit()
    finally:
        engine.dispose()


def _seed_firm_staff(url: str) -> None:
    """On an install with a firm profile (#1961), a new company starts with
    the firm's staff and their roles: a users row for each, with no
    password of its own, and the firm's id (app/services/firm_users.py).
    Nothing on an install without one. A firm profile that cannot be read
    raises, and the company is not made: a firm's company is never made
    with no one in it."""
    from app.services import firm_store, firm_users

    directory = firm_store.load(assume_supported=True)
    if directory is None:
        return
    engine = create_engine(url, hide_parameters=True)
    try:
        with Session(engine) as session:
            firm_users.seed(session, directory)
            session.commit()
    finally:
        engine.dispose()
        firm_users.forget_grants()


def manifest_create_company(
    name: str,
    *,
    books_name: str | None = None,
    sample: bool = False,
    sandbox: bool = False,
    file_name: str | None = None,
    company_type: str | None = None,
) -> dict:
    """Create a new company file: migrate it, seed it, register it.

    ``file_name`` is the file's name as typed under File name, without
    ".db"; left out, it is made from the company's name. ``company_type`` is
    the Company Type chosen for it (business when left out).

    ``books_name`` is the name written into the books when it differs from
    the picker's (the sample company, #684); ``sample`` marks the manifest
    entry as one, and ``sandbox`` as a developer sandbox (#1792)."""
    name = (name or "").strip()
    if not name:
        return {"success": False, "error": "Company name is required"}

    from app.services.company_type import refusal

    refused = refusal(company_type)
    if refused:
        return {"success": False, "error": refused}

    file_name = (file_name or "").strip()
    if file_name:
        filename = safe_company_filename(file_name.lower() + ".db")
        if filename is None:
            return {"success": False, "error": INVALID_FILE_NAME}
    else:
        filename = company_filename_for(name)
    if filename is None:
        return {
            "success": False,
            "error": "Company name must contain at least one letter or number",
        }

    manifest = _read_manifest()
    # company_filename_for() already sanitized, but re-check containment
    # with the normpath + startswith pattern (the guard CodeQL documents
    # as the py/path-injection barrier) before any filesystem use.
    companies_root = os.path.normpath(str(companies_dir()))
    candidate = os.path.normpath(os.path.join(companies_root, filename))
    if not candidate.startswith(companies_root + os.sep):
        return {"success": False, "error": "Invalid company file name"}
    db_path = Path(candidate)
    if any(c.get("file") == filename for c in manifest["companies"]) or (
        db_path.exists()
    ):
        # what to do about it is said too (the 2.33.3 gate, skytech P1-2): a
        # name left blank made the file's name, so the company's name is
        # what to change, or a file name of its own
        how = (
            "Choose another file name."
            if file_name
            else "Give this company a different name, or a file name of its own."
        )
        return {
            "success": False,
            "error": said("A company file named '{}' already exists. " + how, filename),
        }
    # A file name of its own (or a company renamed since) must not make two
    # companies of one name: the name is how a person, and a program, tells
    # which books it reached.
    same_name = next(
        (
            c.get("file") or ""
            for c in manifest["companies"]
            if (c.get("name") or "").strip().lower() == name.lower()
        ),
        None,
    )
    if same_name is not None:
        return {
            "success": False,
            "error": said(
                "Another company file ({}) is already named '{}'. Choose "
                "a name that tells the two apart.",
                same_name,
                name,
            ),
        }

    companies_dir().mkdir(parents=True, exist_ok=True)
    url = "sqlite:///" + db_path.as_posix()
    try:
        _init_company_db(url, company_name=books_name or name)
        _set_company_type(url, company_type)
        _seed_firm_staff(url)
    except Exception:
        logger.exception("Failed to create company database %s", filename)
        db_path.unlink(missing_ok=True)
        return {
            "success": False,
            "error": "Failed to create company database. Check logs for details.",
        }

    entry = {"name": name, "file": filename}
    if sample:
        entry["sample"] = True
    if sandbox:
        entry["sandbox"] = True
    manifest["companies"].append(entry)
    if not manifest.get("last_opened"):
        manifest["last_opened"] = filename
    _write_manifest(manifest)

    return {"success": True, "name": name, "file": filename}


# ---------------------------------------------------------------------------
# Route-facing API — branches on the active database dialect
# ---------------------------------------------------------------------------


def _base_url():
    """Get the base URL without database name."""
    # postgresql://user:pass@host:port/dbname → postgresql://user:pass@host:port/
    parts = DATABASE_URL.rsplit("/", 1)
    return parts[0] + "/"


def list_companies(db: Session) -> list[dict]:
    if _is_sqlite():
        # Reconcile before answering: a file staged by hand (or renamed by
        # an older build) can carry a manifest name the books no longer use.
        try:
            from app.services.settings_service import get_setting_raw

            sync_manifest_name(get_setting_raw(db, "company_name"))
        except Exception:
            logger.exception("Could not reconcile the manifest name")
        return manifest_list_companies()

    from app.models.companies import Company

    # Postgres: the server serves exactly one database — the one DATABASE_URL
    # names — and the companies table describes the OTHERS it can create.
    # A client still needs is_current to know which books it reached (the
    # fixture's write guard refuses without it, and a Docker install has no
    # Company row for its own database), so the served database is always
    # listed, flagged, and named from settings.company_name.
    current_db = _current_database_name()
    rows = []
    found_current = False
    for c in db.query(Company).filter(Company.is_active).all():
        is_current = bool(current_db) and c.database_name == current_db
        found_current = found_current or is_current
        rows.append(
            {
                "id": c.id,
                "name": c.name,
                "database_name": c.database_name,
                "description": c.description,
                "last_accessed": (
                    c.last_accessed.isoformat() if c.last_accessed else None
                ),
                "is_current": is_current,
                "sample": c.description == SAMPLE_DESCRIPTION,
            }
        )
        if c.description == SANDBOX_DESCRIPTION:
            rows[-1]["sandbox"] = True
    if current_db and not found_current:
        from app.services.settings_service import get_setting_raw

        rows.append(
            {
                "id": None,
                "name": get_setting_raw(db, "company_name") or current_db,
                "database_name": current_db,
                "description": "the database this server is connected to",
                "last_accessed": None,
                "is_current": True,
                "sample": False,
            },
        )
    return by_name(rows)


def _current_database_name() -> str | None:
    """The database name in a Postgres DATABASE_URL (query string dropped)."""
    if _is_sqlite() or "/" not in DATABASE_URL:
        return None
    tail = DATABASE_URL.rsplit("/", 1)[1]
    return tail.split("?", 1)[0] or None


def create_company(
    db: Session,
    name: str,
    database_name: str = None,
    description: str = None,
    *,
    books_name: str | None = None,
    sample: bool = False,
    company_type: str | None = None,
) -> dict:
    """Create a new company database (Postgres DB or SQLite file per mode).
    ``database_name`` is what the form calls File name."""
    if _is_sqlite():
        return manifest_create_company(
            name,
            books_name=books_name,
            sample=sample,
            file_name=database_name,
            company_type=company_type,
        )

    from app.services.company_type import refusal

    refused = refusal(company_type)
    if refused:
        return {"success": False, "error": refused}

    if not database_name:
        return {"success": False, "error": "File name is required"}

    # Validate database_name to prevent SQL injection
    if not _VALID_DB_NAME.fullmatch(database_name):
        return {
            "success": False,
            "error": INVALID_FILE_NAME,
        }

    from app.models.companies import Company

    # Check if company already exists
    existing = db.query(Company).filter(Company.database_name == database_name).first()
    if existing:
        return {
            "success": False,
            "error": said("The file name '{}' is already in use", database_name),
        }

    # Create the database
    base_url = _base_url()
    try:
        # Connect to postgres system database to create new DB
        system_engine = create_engine(
            base_url + "postgres", isolation_level="AUTOCOMMIT"
        )
        with system_engine.connect() as conn:
            # database_name is validated above against strict alphanumeric pattern;
            # dialect-level quoting is defence-in-depth for the DDL statement,
            # which cannot use bound parameters.
            quoted_db_name = conn.dialect.identifier_preparer.quote(database_name)
            conn.exec_driver_sql(f"CREATE DATABASE {quoted_db_name}")
        system_engine.dispose()

        # Bring the new database to the current schema and seed it
        # (alembic upgrade head + Chart of Accounts), matching what the
        # SQLite path (manifest_create_company) and the Docker entrypoint
        # both do. A create_all-only database would boot with zero accounts
        # and no alembic version stamp, so future upgrades would not apply
        # cleanly.
        _init_company_db(base_url + database_name, company_name=books_name or name)
        _set_company_type(base_url + database_name, company_type)

        # Register in master DB
        company = Company(
            name=name, database_name=database_name, description=description
        )
        db.add(company)
        db.commit()

        return {
            "success": True,
            "company_id": company.id,
            "database_name": database_name,
        }

    except Exception:
        logger.exception("Failed to create company database %s", database_name)
        return {
            "success": False,
            "error": "Failed to create company database. Check server logs for details.",
        }


def get_company_db_url(database_name: str) -> str:
    """Get the full database URL for a company."""
    return _base_url() + database_name


def _seed_sample_db(url: str) -> dict:
    """Build Henry Brown's books in the new company database at ``url``,
    opened the way _init_company_db opens it to seed the chart."""
    from app.seed.irs_sample import apply_company_settings, seed_sample

    engine = create_engine(url, hide_parameters=True)
    try:
        with Session(engine) as session:
            try:
                apply_company_settings(session)
                made = seed_sample(session)
                session.commit()
            except Exception:
                session.rollback()
                raise
    finally:
        engine.dispose()
    return made


def _drop_manifest_entry(filename: str) -> None:
    manifest = _read_manifest()
    manifest["companies"] = [
        c for c in manifest["companies"] if c.get("file") != filename
    ]
    if manifest.get("last_opened") == filename:
        manifest["last_opened"] = (
            manifest["companies"][0]["file"] if manifest["companies"] else None
        )
    _write_manifest(manifest)


def _free_file_name(base: str) -> tuple[str, str, Path]:
    """(company name, file name, path) for a new company called ``base``, or
    ``base 2`` and on when there is one already."""
    taken = {c.get("file") for c in _read_manifest()["companies"]}
    name, n = base, 1
    while True:
        filename = company_filename_for(name)
        path = company_db_path(filename) if filename else None
        if (
            filename not in taken
            and path is not None
            and not path.exists()
            and company_name_taken_by(name) is None
        ):
            return name, filename, path
        n += 1
        name = f"{base} {n}"


def _free_database_name(db: Session, base: str, database: str) -> tuple[str, str]:
    """The same for a PostgreSQL server: (company name, database name)."""
    from app.models.companies import Company

    taken = {c.database_name for c in db.query(Company).all()}
    taken.add(_current_database_name())
    name, database_name, n = base, database, 1
    while database_name in taken:
        n += 1
        name, database_name = f"{base} {n}", f"{database}_{n}"
    return name, database_name


def _unmake_company_file(filename: str, path: Path | None = None) -> None:
    """Take back a new company file whose books could not be filled in.

    The file is found from its own validated name in the companies folder,
    never from a path handed in: what is removed is a company file of this
    install and the two files SQLite keeps beside it, and nothing else."""
    _drop_manifest_entry(filename)
    safe = safe_company_filename(filename)
    if safe is None:
        return
    # normpath + startswith is the containment guard CodeQL recognizes for
    # py/path-injection (as app.services.backup_service.restore_backup does)
    root = os.path.normpath(str(companies_dir()))
    for suffix in ("", "-wal", "-shm"):
        candidate = os.path.normpath(os.path.join(root, safe + suffix))
        if candidate.startswith(root + os.sep):
            Path(candidate).unlink(missing_ok=True)


def create_sample_company(db: Session) -> dict:
    """Try a sample company (#684): a new company file named "Sample: Henry
    Brown's Auto Body Shop", made the way + New Company makes one, then
    filled with Henry Brown's books (app/seed/irs_sample.py). A second is
    numbered; the company this request works in is never opened."""
    if _is_sqlite():
        name, filename, path = _free_file_name(SAMPLE_COMPANY_NAME)
        result = manifest_create_company(
            name, books_name=SAMPLE_BOOKS_NAME, sample=True
        )
        if not result.get("success"):
            return result
        url = "sqlite:///" + path.as_posix()
        try:
            made = _seed_sample_db(url)
        except Exception:
            logger.exception("Failed to build the sample books in %s", filename)
            _unmake_company_file(filename, path)
            return {
                "success": False,
                "error": "Failed to build the sample company. Check logs for details.",
            }
        return {**result, "sample": True, "made": _counts(made)}

    name, database_name = _free_database_name(
        db, SAMPLE_COMPANY_NAME, SAMPLE_DATABASE_NAME
    )
    result = create_company(
        db,
        name,
        database_name,
        SAMPLE_DESCRIPTION,
        books_name=SAMPLE_BOOKS_NAME,
        sample=True,
    )
    if not result.get("success"):
        return result
    try:
        made = _seed_sample_db(get_company_db_url(database_name))
    except Exception:
        logger.exception("Failed to build the sample books in %s", database_name)
        return {
            "success": False,
            "error": "The sample company was created but its books could not be "
            "filled in. Check server logs for details.",
        }
    return {**result, "name": name, "sample": True, "made": _counts(made)}


def _counts(made: dict) -> dict:
    return {k: (str(v) if not isinstance(v, int) else v) for k, v in made.items()}
