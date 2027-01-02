# ============================================================================
# The firm's staff across every company on the install (#1961, stage 2).
#
# A firm administrator puts one person into every company the firm has, or
# takes them out of every one, in one step; looks at the companies a person
# is in; and changes one of them. Each company is a file of its own, so the
# work is a run: the companies are opened one after another, each for the
# moment its change takes, and every company gets an answer of its own
# (done, already so, or skipped and why). Nothing is skipped silently, and a
# run can be made again: a company that is already as asked says so.
#
# A run works in a thread of its own. The request that starts it answers at
# once with the run's id, and the page asks how far it is; no request stays
# open for the length of a run, and the firm directory's lock is never held
# across companies (the directory is read once at the start, and written
# once at the end: one line in the firm's log with the counts). One run at a
# time on an install.
#
# A company that is not the one this server was started for is opened with
# an engine of its own for that moment and closed again: a firm with a few
# hundred companies never holds a few hundred files open, and the desktop
# app, whose server has one company open, reaches the others the same way.
# A change goes through the app's own session class, so each company's audit
# log gets its line, under the firm administrator's name.
# ============================================================================

import logging
import secrets
import threading
import time
from contextlib import contextmanager
from datetime import date

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.pool import QueuePool

from app.services import firm_store, firm_users

logger = logging.getLogger(__name__)

DONE = "done"
ALREADY = "already"
SKIPPED = "skipped"

MISSING = "The company file is missing from the company folder."
LOCKED = (
    "The company file is encrypted and locked. Open it in SlowBooks Pro with "
    "its key, then run this again."
)
BEHIND = (
    "The company has not been opened in this version of SlowBooks Pro yet. "
    "Open it once, then run this again."
)
NOT_OPENABLE = "The company could not be opened now. Run this again."
NOT_IN_FIRM = "The company is not part of the firm profile."
LOCAL_HAS_NAME = (
    "A user of the company's own already has that username. Nothing was changed there."
)
LAST_ADMIN = (
    "It would leave the company with no active administrator. Make someone "
    "else an administrator there first."
)
RUN_UNDER_WAY = (
    "Another run over the firm's companies is under way. Wait for it to "
    "finish, then try again."
)
NO_RUN = "That run is not here any more. Start it again."
SOURCE = "firm staff"


class Unreachable(Exception):
    """A company that cannot be worked in now. ``str(exc)`` is one of this
    module's own sentences."""


class Busy(Exception):
    """A run is under way."""


def listed() -> list[dict]:
    """Every company on this install, in the list's order: [{"file",
    "name"}]."""
    from app.services import served_companies

    return [
        {"file": r["file"], "name": r["name"] or r["file"].removesuffix(".db")}
        for r in served_companies.listed()
    ]


def _key_resolver(filename: str):
    from app.services import firm_window

    return firm_window.key_resolver(filename)


@contextmanager
def opened(filename: str):
    """A session in one of the install's company files, for one change. The
    company this server was started for keeps the server's own engine; any
    other is opened for the block and closed after it. Raises Unreachable
    for a file that is missing, encrypted and locked, or not yet at this
    version's schema."""
    import app.database as db_module
    from app.services import company_file, company_service

    path = company_service.company_db_path(filename or "")
    if path is None or not path.exists():
        raise Unreachable(MISSING)
    # Whatever company the request is in, the session below is bound here.
    with db_module.use_company(None):
        if filename == db_module.started_company_file():
            db = db_module.SessionLocal()
            try:
                yield db
            finally:
                db.close()
            return
        if company_file.is_encrypted_file(path):
            from app.services import firm_window

            key = firm_window.key_for(filename) if company_file.available() else None
            if key is None:
                raise Unreachable(LOCKED)
            try:
                company_file.verify_key(path, key)
            except company_file.CompanyFileLocked:
                raise Unreachable(LOCKED) from None
        url = "sqlite:///" + path.as_posix()
        # one connection, kept for the block and closed with the engine
        engine = company_file.create_sqlite_engine(
            url,
            _key_resolver(filename),
            poolclass=QueuePool,
            pool_size=1,
            max_overflow=0,
            hide_parameters=True,
        )
        db_module.enable_sqlite_tuning(engine)
        try:
            db = db_module.SessionLocal(bind=engine)
            try:
                if not _at_this_version(db):
                    raise Unreachable(BEHIND)
                yield db
            finally:
                db.close()
        finally:
            engine.dispose()


_head: dict = {}


def _migration_head() -> str | None:
    """This build's migration head, worked out once (reading the migration
    scripts takes a tenth of a second, and a run opens hundreds of files)."""
    if "head" not in _head:
        from pathlib import Path

        from alembic.config import Config
        from alembic.script import ScriptDirectory

        root = Path(__file__).resolve().parent.parent.parent
        cfg = Config(str(root / "alembic.ini"))
        cfg.set_main_option("script_location", str(root / "migrations"))
        _head["head"] = ScriptDirectory.from_config(cfg).get_current_head()
    return _head["head"]


def _at_this_version(db: Session) -> bool:
    """Whether a company file is at this build's schema: the check the
    server makes of a company before it serves it (app.main), for a file
    opened only for a moment. A file with no migration mark is a new one.
    One that is behind, or a newer build's, is left alone."""
    from sqlalchemy import text

    try:
        head = _migration_head()
    except Exception:
        logger.exception("could not determine the migration head")
        return False
    try:
        has = db.execute(
            text(
                "SELECT 1 FROM sqlite_master WHERE type='table' "
                "AND name='alembic_version'"
            )
        ).first()
        if not has:
            return True
        row = db.execute(text("SELECT version_num FROM alembic_version")).first()
    finally:
        db.rollback()
    current = row[0] if row else None
    return current is None or not head or current == head


# ---------------------------------------------------------------------------
# One company
# ---------------------------------------------------------------------------


def _stamp(db: Session, actor: str) -> None:
    db.info["acting_username"] = actor
    db.info["audit_source"] = SOURCE
    # the lists of companies people are offered are worked out again
    firm_users.forget_grants()


def _row(db: Session, username: str):
    from app.models.users import User

    return db.query(User).filter(User.username == username).first()


def other_admins(db: Session, directory: dict, besides_id=None) -> int:
    """The active administrators this company would still have: its own
    (not past an end date), and firm rows of people whose firm sign-in is
    on, when the company is the firm's."""
    from app.models.users import ROLE_ADMIN, User

    rows = db.query(User).filter(User.role == ROLE_ADMIN, User.is_active).all()
    people = directory.get("people", {}) if directory else {}
    in_firm = firm_users.belongs(db, directory) if directory else False
    count = 0
    for user in rows:
        if besides_id is not None and user.id == besides_id:
            continue
        if user.auth_source == "local":
            if user.expires_on is None or date.today() <= user.expires_on:
                count += 1
        elif user.auth_source == firm_users.FIRM and in_firm:
            if (people.get(user.username) or {}).get("is_active"):
                count += 1
    return count


def where(db: Session, directory: dict, username: str) -> dict:
    """Whether this person is in this company, and as what. Reads only."""
    if not firm_users.belongs(db, directory):
        return {"outcome": SKIPPED, "note": NOT_IN_FIRM}
    row = _row(db, username)
    if row is None:
        return {"outcome": DONE, "here": "out"}
    if row.auth_source != firm_users.FIRM:
        return {"outcome": DONE, "here": "local", "note": LOCAL_HAS_NAME}
    return {
        "outcome": DONE,
        "here": "in" if row.is_active else "off",
        "role": row.role,
    }


def put_in(db: Session, directory: dict, actor: str, username: str, role) -> dict:
    """Put this firm person in this company. ``role`` None is the role they
    have in the firm. A person already in it keeps the role the company
    gave them."""
    from app.models.users import VALID_ROLES, User
    from app.services.auth import bump_session_version

    if not firm_users.belongs(db, directory):
        return {"outcome": SKIPPED, "note": NOT_IN_FIRM}
    record = directory["people"].get(username) or {}
    role = role or record.get("role")
    if role not in VALID_ROLES:
        return {"outcome": SKIPPED, "note": "Invalid role"}
    row = _row(db, username)
    if row is not None and row.auth_source != firm_users.FIRM:
        return {"outcome": SKIPPED, "note": LOCAL_HAS_NAME}
    if row is not None and row.is_active:
        return {"outcome": ALREADY, "here": "in", "role": row.role}
    _stamp(db, actor)
    if row is None:
        db.add(
            User(
                username=username,
                display_name=record.get("display_name") or username.title(),
                password_hash=firm_users.NO_PASSWORD,
                auth_source=firm_users.FIRM,
                role=role,
                is_active=True,
            )
        )
        note = "Added."
    else:
        row.is_active = True
        row.role = role
        bump_session_version(row)
        note = "Was turned off here; turned back on."
    db.commit()
    return {"outcome": DONE, "here": "in", "role": role, "note": note}


def take_out(db: Session, directory: dict, actor: str, username: str) -> dict:
    """Turn this firm person's row in this company off. The row stays: the
    company's audit log names it."""
    from app.models.users import ROLE_ADMIN
    from app.services.auth import bump_session_version

    if not firm_users.belongs(db, directory):
        return {"outcome": SKIPPED, "note": NOT_IN_FIRM}
    row = _row(db, username)
    if row is None or row.auth_source != firm_users.FIRM:
        return {"outcome": ALREADY, "here": "out"}
    if not row.is_active:
        return {"outcome": ALREADY, "here": "off", "role": row.role}
    if row.role == ROLE_ADMIN and other_admins(db, directory, row.id) == 0:
        return {"outcome": SKIPPED, "here": "in", "role": row.role, "note": LAST_ADMIN}
    _stamp(db, actor)
    row.is_active = False
    bump_session_version(row)
    db.commit()
    return {"outcome": DONE, "here": "off", "role": row.role}


def change(
    db: Session, directory: dict, actor: str, username: str, role, is_active
) -> dict:
    """One company: this person's role there, and whether they are in it.
    Putting in a person who has no row makes the row."""
    from app.models.users import ROLE_ADMIN, VALID_ROLES
    from app.services.auth import bump_session_version

    if not firm_users.belongs(db, directory):
        return {"outcome": SKIPPED, "note": NOT_IN_FIRM}
    if role is not None and role not in VALID_ROLES:
        return {"outcome": SKIPPED, "note": "Invalid role"}
    row = _row(db, username)
    if row is None or (row.auth_source == firm_users.FIRM and not row.is_active):
        if is_active is not True:
            return {"outcome": ALREADY, "here": "out" if row is None else "off"}
        return put_in(db, directory, actor, username, role)
    if row.auth_source != firm_users.FIRM:
        return {"outcome": SKIPPED, "note": LOCAL_HAS_NAME}
    if is_active is False:
        return take_out(db, directory, actor, username)
    if role is None or role == row.role:
        return {"outcome": ALREADY, "here": "in", "role": row.role}
    if row.role == ROLE_ADMIN and other_admins(db, directory, row.id) == 0:
        return {"outcome": SKIPPED, "here": "in", "role": row.role, "note": LAST_ADMIN}
    _stamp(db, actor)
    row.role = role
    bump_session_version(row)
    db.commit()
    return {"outcome": DONE, "here": "in", "role": role}


def in_one(filename: str, step) -> dict:
    """Run ``step(db)`` in one company; what could not be done is an answer
    too, in one of this module's sentences."""
    try:
        with opened(filename) as db:
            try:
                return step(db)
            except OperationalError:
                db.rollback()
                logger.warning("a firm change found a company busy")
                return {"outcome": SKIPPED, "note": NOT_OPENABLE}
    except Unreachable as exc:
        return {"outcome": SKIPPED, "note": _own_sentence(str(exc))}
    except Exception:
        logger.exception("a firm change could not be made in a company")
        return {"outcome": SKIPPED, "note": NOT_OPENABLE}


def _own_sentence(given: str) -> str:
    for sentence in (MISSING, LOCKED, BEHIND, NOT_OPENABLE):
        if sentence == given:
            return sentence
    return NOT_OPENABLE


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------

_runs: dict[str, dict] = {}
_threads: dict[str, threading.Thread] = {}
_runs_lock = threading.Lock()
_KEEP_RUNS = 20


def counts(results: list[dict]) -> dict:
    out = {DONE: 0, ALREADY: 0, SKIPPED: 0}
    for r in results:
        out[r.get("outcome", SKIPPED)] = out.get(r.get("outcome", SKIPPED), 0) + 1
    return out


def start(
    kind: str,
    actor: str,
    subject: str,
    step=None,
    finish=None,
    files=None,
    work=None,
) -> str:
    """Start a run over the install's companies (or ``files`` of them):
    ``step(db, company)`` in each, in a thread of its own. ``finish(run)``
    once at the end. A run that is more than one pass gives ``work(run,
    companies)`` in place of ``step`` and notes each company's answer
    itself (note). Returns the run's id. Raises Busy while another run is
    under way."""
    companies = listed()
    if files is not None:
        wanted = set(files)
        companies = [c for c in companies if c["file"] in wanted]
    run = {
        "id": secrets.token_urlsafe(12),
        "kind": kind,
        "actor": actor,
        "subject": subject,
        "state": "running",
        "total": len(companies),
        "done": 0,
        "results": [],
        "started": time.time(),
        "seconds": None,
    }
    with _runs_lock:
        if any(r["state"] == "running" for r in _runs.values()):
            raise Busy(RUN_UNDER_WAY)
        for old in sorted(_runs.values(), key=lambda r: r["started"])[:-_KEEP_RUNS]:
            _runs.pop(old["id"], None)
            _threads.pop(old["id"], None)
        _runs[run["id"]] = run
    thread = threading.Thread(
        target=_work, args=(run, companies, step, finish, work), daemon=True
    )
    _threads[run["id"]] = thread
    thread.start()
    return run["id"]


def note(run: dict, company: dict, result: dict) -> None:
    """One company's answer in a run."""
    with _runs_lock:
        run["results"].append({**company, **result})
        run["done"] += 1


def _work(run: dict, companies: list[dict], step, finish, work=None) -> None:
    try:
        if work is not None:
            try:
                work(run, companies)
            except Exception:
                logger.exception("a firm run failed")
                run["trouble"] = True
            return
        for company in companies:
            result = in_one(company["file"], lambda db, c=company: step(db, c))
            note(run, company, result)
        if finish is not None:
            try:
                finish(run)
            except Exception:
                logger.exception("a firm run's last step failed")
                run["trouble"] = True
    finally:
        with _runs_lock:
            run["seconds"] = round(time.time() - run["started"], 2)
            run["state"] = "finished"


def progress(run_id: str, actor: str) -> dict | None:
    """How far a run is, for the firm administrator who started it."""
    with _runs_lock:
        run = _runs.get(run_id)
        if run is None or run["actor"] != actor:
            return None
        results = [dict(r) for r in run["results"]]
        out = {k: run[k] for k in ("id", "kind", "subject", "state", "total", "done")}
    out["results"] = results
    out["counts"] = counts(results)
    for extra in ("trouble", "refused", "removed"):
        if run.get(extra):
            out[extra] = run[extra]
    return out


def leave_run(run_id: str) -> dict | None:
    """The run that removes the firm profile, by its id alone."""
    with _runs_lock:
        run = _runs.get(run_id)
        if run is None or run["kind"] != "leave":
            return None
        actor = run["actor"]
    return progress(run_id, actor)


def kept(run_id: str, actor: str) -> dict | None:
    """The run itself, with whatever its steps kept aside for a later step
    (never sent to a page)."""
    with _runs_lock:
        run = _runs.get(run_id)
        return run if run is not None and run["actor"] == actor else None


def wait(run_id: str, timeout: float = 120.0) -> None:
    """Wait for a run to end (tests, and a caller that needs the result)."""
    thread = _threads.get(run_id)
    if thread is not None:
        thread.join(timeout)


def forget_runs() -> None:
    for thread in list(_threads.values()):
        thread.join(30)
    with _runs_lock:
        _runs.clear()
        _threads.clear()


# ---------------------------------------------------------------------------
# A person across the firm's companies
# ---------------------------------------------------------------------------

ADD = "add"
REMOVE = "remove"
LOOK = "look"


def person_run(actor: str, username: str, action: str, role=None) -> str:
    """Start a run for one person: into every company of the firm, out of
    every one, or a look at where they are."""
    directory = firm_store.load()
    if not directory or username not in directory["people"]:
        raise firm_store.FirmError(firm_store.NO_PERSON_MESSAGE)

    if action == ADD:

        def step(db, company):
            return put_in(db, directory, actor, username, role)

    elif action == REMOVE:

        def step(db, company):
            return take_out(db, directory, actor, username)

    else:

        def step(db, company):
            return where(db, directory, username)

    def finish(run):
        if action == LOOK:
            return
        tally = counts(run["results"])
        firm_store.audit(
            actor,
            "put in every company" if action == ADD else "taken out of every company",
            username,
            {
                **({"role": role or "the role in the firm"} if action == ADD else {}),
                "companies": run["total"],
                "done": tally[DONE],
                "already_so": tally[ALREADY],
                "skipped": tally[SKIPPED],
            },
        )

    return start(action, actor, username, step, finish)
