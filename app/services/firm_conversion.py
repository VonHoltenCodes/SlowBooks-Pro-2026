# ============================================================================
# Turning an install that already has companies into a firm, and back
# (#1961, stage 2).
#
# Making the firm profile changes the sign-in for the whole install at once:
# the sign-in page asks who you are and names no company. So every company
# gets an address of its own first (its direct sign-in code), and each
# company stays OUT of the firm, working through that address with its own
# users exactly as before, until someone proves they are an administrator of
# THAT company: its own administrator's username and password, checked
# against that company's own users. Nobody gains a company they could not
# already open.
#
# A company brought in keeps its own users. Each stays a user of the
# company's own unless the administrator matches them to a firm person, by
# name, one at a time: then that row becomes the firm person's row there
# and its password is gone (the firm's sign-in is the password). The firm's
# other staff get rows with their firm roles. The company keeps an active
# administrator throughout.
#
# Removing the firm profile is the way back: every company of the firm must
# have an active administrator of its own, with a password of its own, or
# be given one in the same step. The firm rows are turned off, each company
# goes back to its own sign-in, and the directory file is moved aside, not
# deleted.
#
# Before either step changes a company, a backup of it is made, and a copy
# of the directory is put beside the backups.
#
# Each of these is a run over the companies (app/services/firm_companies.py).
# ============================================================================

import logging
import os
import re
import time
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.services import firm_companies, firm_store, firm_users
from app.services.firm_companies import ALREADY, DONE, SKIPPED

logger = logging.getLogger(__name__)

NOT_PROVED = (
    "That username and password are not an administrator's in this company. "
    "It was left as it is."
)
NOBODYS = "Nobody has set this company up yet, so it needs no proof."
IN_THE_FIRM = "Already in the firm."
PROVE_FIRST = (
    "Nobody has proved to be an administrator of this company in this step. "
    "It was left as it is."
)
NO_BACKUP = "A backup of the company could not be made first, so nothing was changed."
PROOF_OLD = "That proof is more than 30 minutes old, or is not here. Prove it again."
PROVING_LOCKED = "Ten attempts in a row were refused. Proving is locked for 15 minutes."
NEEDS_ADMIN = (
    "It has no active administrator of its own with a password. Give one in "
    "this step, or add one in the company first."
)
ADMIN_NAME_TAKEN = (
    "One of the company's own users already has the username given for the "
    "new administrator, and is not an active administrator."
)
BLOCKED = "Nothing was changed: the companies named below have to be put right first."
PROOF_MINUTES = 30
BACKUP_TAG = "before-firm"
SOURCE = "firm profile"


# ---------------------------------------------------------------------------
# A backup of a company before it is changed
# ---------------------------------------------------------------------------


def backup(db: Session, filename: str, notes: str) -> bool:
    """A backup of this company file in the backups folder, named for the
    company and listed among its backups, made with SQLite's own backup
    method. False when it could not be made."""
    from app.models.backups import Backup
    from app.services import backup_service, company_file, company_service

    src = company_service.company_db_path(filename)
    if src is None or not src.exists():
        return False
    slug = re.sub(r"[^a-z0-9]+", "-", src.stem.lower()).strip("-")[:60].strip("-")
    slug = slug or "company"
    if slug == backup_service.LEGACY_SLUG:
        slug = f"{slug}-books"
    folder = Path(backup_service.BACKUP_DIR)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"{slug}_{stamp}-{BACKUP_TAG}"
    name = f"{base}.db"
    n = 2
    while (folder / name).exists():
        name = f"{base}-{n}.db"
        n += 1
    target = folder / name
    try:
        folder.mkdir(parents=True, exist_ok=True)
        key = (
            company_file.install_key() if company_file.is_encrypted_file(src) else None
        )
        with closing(company_file.connect_raw(src, key)) as source, closing(
            company_file.connect_raw(target, key)
        ) as dest:
            source.backup(dest)
        try:
            os.chmod(target, 0o600)
        except OSError:
            logger.warning("could not restrict access to a backup")
        db.add(
            Backup(
                filename=name,
                file_size=target.stat().st_size,
                backup_type="manual",
                notes=notes,
            )
        )
        db.commit()
        return True
    except Exception:
        logger.exception("a backup before a firm change failed")
        db.rollback()
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        return False


# ---------------------------------------------------------------------------
# Looking at the install
# ---------------------------------------------------------------------------


def _local_admins(db: Session) -> list:
    """The company's own active administrators who have a password."""
    from app.models.users import ROLE_ADMIN, User

    return [
        u
        for u in db.query(User)
        .filter(User.auth_source == "local", User.role == ROLE_ADMIN, User.is_active)
        .order_by(User.username)
        .all()
        if (u.expires_on is None or date.today() <= u.expires_on)
        and (u.password_hash or "").startswith("$")
    ]


def survey(db: Session, directory: dict, company: dict, links: dict) -> dict:
    """Where a company stands: in the firm, out of it (with its own
    address), or nobody's yet. Reads only."""
    code = links.get(company["file"])
    out = {
        "outcome": DONE,
        "path": "/?company=" + code if code else None,
    }
    if firm_users.belongs(db, directory):
        out["here"] = "firm"
        out["own_admins"] = len(_local_admins(db))
    elif firm_users.unclaimed(db):
        out["here"] = "new"
    else:
        out["here"] = "own"
    return out


def survey_run(actor: str) -> str:
    directory = firm_store.load()
    links = firm_store.links()
    return firm_companies.start(
        "survey", actor, "", lambda db, c: survey(db, directory, c, links)
    )


# ---------------------------------------------------------------------------
# Making the firm profile on an install that has companies
# ---------------------------------------------------------------------------


def make(
    actor_note: str, firm_name: str, username: str, display_name: str, password: str
) -> dict:
    """Make the firm profile and give every company on the install a direct
    sign-in address of its own. No company is changed: each stays out of
    the firm until it is brought in. Raises firm_store.FirmError."""
    made = firm_store.create(firm_name, username, display_name, password)
    username = made["username"]
    firm_store.make_missing_links(
        username, [c["file"] for c in firm_companies.listed()]
    )
    firm_store.audit(
        username,
        "firm profile set up on an install with companies",
        username,
        {"by": actor_note, "companies": len(firm_companies.listed())},
    )
    firm_store.copy_to_backups()
    return made


# ---------------------------------------------------------------------------
# Proving to be a company's administrator
# ---------------------------------------------------------------------------


def _users_out(db: Session) -> list[dict]:
    from app.models.users import User

    return [
        {
            "username": u.username,
            "display_name": u.display_name or "",
            "role": u.role,
            "is_active": bool(u.is_active),
        }
        for u in db.query(User)
        .filter(User.auth_source == "local")
        .order_by(User.username)
        .all()
    ]


def prove(db: Session, directory: dict, username: str, password: str, dummy: str):
    """Whether this username and password are an active administrator's of
    this company's own. One password check whatever is found; a username
    that is not there, a user who is not an administrator and a wrong
    password are one answer. Returns (result, may be brought in, checked):
    ``checked`` is True or False when a password was checked here and was
    or was not an administrator's, and None when none was (a company in
    the firm already, or one nobody has set up, which needs no proof and
    so is none)."""
    if firm_users.belongs(db, directory):
        return {"outcome": ALREADY, "note": IN_THE_FIRM}, False, None
    if firm_users.unclaimed(db):
        result = {"outcome": DONE, "here": "new", "note": NOBODYS, "users": []}
        return result, True, None
    if not _own_admin(db, username, password, dummy):
        return {"outcome": SKIPPED, "note": NOT_PROVED}, False, False
    return {"outcome": DONE, "here": "own", "users": _users_out(db)}, True, True


def _own_admin(db: Session, username: str, password: str, dummy: str) -> bool:
    """Whether this username and password are an active administrator's of
    this company's own. One password check whatever is found."""
    from app.models.users import ROLE_ADMIN, User
    from app.services.auth import ensure_admin_user, verify_password

    ensure_admin_user(db)  # a book from before users: its operator's row
    name = (username or "").strip().lower()
    user = (
        db.query(User)
        .filter(User.auth_source == "local", User.username == name, User.is_active)
        .first()
    )
    if user is not None and user.expires_on is not None:
        if date.today() > user.expires_on:
            user = None
    stored = user.password_hash if user is not None else dummy
    good = verify_password(password, stored)
    return bool(good and user is not None and user.role == ROLE_ADMIN)


def not_administered(
    sign_ins: list[tuple[str, str]], proved_nothing: list | None = None
) -> list[str]:
    """Before there is a firm profile, on a server serving several
    companies: the names of the companies somebody has set up that none of
    these usernames and passwords is an active administrator of.

    Setting a firm profile up changes the sign-in page of every company on
    the install and makes the person doing it the firm's administrator. On
    a server that is every company's decision, not one company's: an
    administrator of one company could otherwise take the front door of
    the others. So it takes an administrator's sign-in for each of them:
    the person's own, and any others typed with it. A company nobody has
    set up does not count, nor one whose file is missing; a company that
    cannot be opened to ask (locked, or behind this version) does.

    ``proved_nothing``, when given, is filled with the positions in
    ``sign_ins`` of those that were checked against a company and were an
    administrator's in none."""
    dummy = firm_store.dummy_hash()
    out = []
    refused: set[int] = set()
    proved: set[int] = set()
    for company in firm_companies.listed():

        def step(db):
            if firm_users.unclaimed(db):
                return {"outcome": firm_companies.DONE}
            for at, (name, word) in enumerate(sign_ins):
                if _own_admin(db, name, word, dummy):
                    proved.add(at)
                    return {"outcome": firm_companies.DONE}
                refused.add(at)
            return {"outcome": firm_companies.SKIPPED, "note": NOT_PROVED}

        result = firm_companies.in_one(company["file"], step)
        if result["outcome"] == firm_companies.DONE:
            continue
        if result.get("note") == firm_companies.MISSING:
            continue
        out.append(company["name"])
    if proved_nothing is not None:
        proved_nothing.extend(sorted(refused - proved))
    return out


def prove_run(actor: str, username: str, password: str, files=None) -> str:
    """Start the run that checks one username and password against the
    companies that are not in the firm (or ``files`` of them). What was
    proved is kept with the run, for the step that brings companies in."""
    if firm_store.proving_locked(actor):
        raise firm_store.FirmError(PROVING_LOCKED)
    directory = firm_store.load()
    dummy = firm_store.dummy_hash()

    def work(run, companies):
        run["proved"] = {}
        checks = {True: 0, False: 0}
        for company in companies:

            def step(db, c=company):
                result, proved, checked = prove(
                    db, directory, username, password, dummy
                )
                if proved:
                    run["proved"][c["file"]] = True
                if checked is not None:
                    checks[checked] += 1
                return result

            firm_companies.note(
                run, company, firm_companies.in_one(company["file"], step)
            )
        run["proved_at"] = time.time()
        # One try. Any password check that failed makes it a failed one,
        # whatever else the same run proved; the count is cleared only by a
        # run whose every check was an administrator's. A run that checked
        # no password (only companies nobody has set up, say) is neither.
        if checks[False]:
            firm_store.note_proof(actor, False)
        elif checks[True]:
            firm_store.note_proof(actor, True)
        tally = firm_companies.counts(run["results"])
        firm_store.audit(
            actor,
            "proved to be a company administrator",
            "",
            {
                "as": (username or "").strip().lower()[:50],
                "companies_tried": run["total"],
                "proved": checks[True],
                "not_proved": tally[SKIPPED],
            },
        )

    return firm_companies.start("prove", actor, "", files=files, work=work)


# ---------------------------------------------------------------------------
# Bringing a company into the firm
# ---------------------------------------------------------------------------


def bring_in(
    db: Session, directory: dict, actor: str, company: dict, matches: dict
) -> dict:
    """Bring one company into the firm: its firm id, a firm row for each of
    the firm's staff, and each of its own users kept as they are unless
    ``matches`` ({the user's username: a firm person's username}) says that
    user IS that firm person. One commit; refused whole if it would leave
    the company with no active administrator."""
    from app.models.users import User
    from app.services import company_keyring, company_service
    from app.services.auth import bump_session_version
    from app.services.settings_service import set_setting

    if firm_users.belongs(db, directory):
        return {"outcome": ALREADY, "note": IN_THE_FIRM}
    if not backup(db, company["file"], "Before the company was brought into the firm"):
        return {"outcome": SKIPPED, "note": NO_BACKUP}
    db.info["acting_username"] = actor
    db.info["audit_source"] = SOURCE
    firm_users.forget_grants()
    people = directory["people"]
    if firm_users.unclaimed(db):
        made = firm_users.seed(db, directory)
        db.commit()
        return {"outcome": DONE, "added": made, "matched": [], "not_added": []}

    rows = {u.username: u for u in db.query(User).all()}
    matched, notes = [], []
    claimed = set()
    for local_name, firm_name in sorted((matches or {}).items()):
        local_name = (local_name or "").strip().lower()
        firm_name = firm_store.clean_username(firm_name)
        row = rows.get(local_name)
        record = people.get(firm_name)
        if row is None or row.auth_source != "local":
            notes.append(f"{local_name}: not one of this company's own users.")
            continue
        if record is None or not record.get("is_active"):
            notes.append(f"{local_name}: {firm_name} is not in the firm.")
            continue
        other = rows.get(firm_name)
        if firm_name in claimed or (other is not None and other is not row):
            notes.append(
                f"{local_name}: {firm_name} already has a sign-in in this company."
            )
            continue
        claimed.add(firm_name)
        rows.pop(local_name, None)
        row.username = firm_name
        row.auth_source = firm_users.FIRM
        row.password_hash = firm_users.NO_PASSWORD
        row.must_change_password = False
        bump_session_version(row)
        rows[firm_name] = row
        matched.append({"was": local_name, "is": firm_name})
    added, not_added = 0, []
    for firm_name, record in sorted(people.items()):
        if not record.get("is_active"):
            continue
        if firm_name in rows:
            if rows[firm_name].auth_source != firm_users.FIRM:
                not_added.append(firm_name)
            continue
        db.add(
            User(
                username=firm_name,
                display_name=record.get("display_name") or firm_name.title(),
                password_hash=firm_users.NO_PASSWORD,
                auth_source=firm_users.FIRM,
                role=record.get("role"),
                is_active=True,
            )
        )
        added += 1
    set_setting(db, firm_users.FIRM_ID_SETTING, directory["firm_id"])
    db.flush()
    if firm_companies.other_admins(db, directory) == 0:
        db.rollback()
        return {"outcome": SKIPPED, "note": firm_companies.LAST_ADMIN}
    db.commit()
    # a user who became a firm person no longer unlocks an encrypted file
    path = company_service.company_db_path(company["file"])
    if path is not None and company_keyring.exists(path):
        for pair in matched:
            company_keyring.forget(path, pair["was"])
    out = {"outcome": DONE, "added": added, "matched": matched, "not_added": not_added}
    if notes:
        out["note"] = " ".join(notes)
    return out


def proved_files(actor: str, run_id: str) -> set | None:
    """The companies a finished proving run of this administrator's proved,
    while the proof is fresh; None when there is no such run."""
    run = firm_companies.kept(run_id, actor)
    if run is None or run["kind"] != "prove" or run["state"] != "finished":
        return None
    if time.time() - run.get("proved_at", 0) > PROOF_MINUTES * 60:
        return None
    return set(run.get("proved", {}))


def bring_in_run(actor: str, proved: set, choices: dict) -> str:
    """Start the run that brings companies in: ``choices`` is {company
    file: {own user: firm person}}; a company not in ``proved`` is left as
    it is and says so."""
    directory = firm_store.load()
    firm_store.copy_to_backups()

    def step(db, company):
        if company["file"] not in proved:
            if firm_users.belongs(db, directory):
                return {"outcome": ALREADY, "note": IN_THE_FIRM}
            return {"outcome": SKIPPED, "note": PROVE_FIRST}
        return bring_in(db, directory, actor, company, choices.get(company["file"]))

    def finish(run):
        tally = firm_companies.counts(run["results"])
        firm_store.audit(
            actor,
            "companies brought into the firm",
            "",
            {
                "companies": run["total"],
                "done": tally[DONE],
                "already_so": tally[ALREADY],
                "skipped": tally[SKIPPED],
            },
        )

    return firm_companies.start(
        "bring-in", actor, "", step, finish, files=list(choices)
    )


# ---------------------------------------------------------------------------
# Removing the firm profile
# ---------------------------------------------------------------------------


def _new_admin_problem(username: str, password: str) -> str | None:
    from app.services.auth import MIN_PASSWORD_LEN

    problem = firm_store.username_problem(firm_store.clean_username(username))
    if problem:
        return problem
    if len(password or "") < MIN_PASSWORD_LEN:
        return f"Password must be at least {MIN_PASSWORD_LEN} characters"
    return None


def ready_to_leave(db: Session, directory: dict, admin_name: str | None) -> dict:
    """Whether this company can go back to its own sign-in: it has an
    active administrator of its own, or can be given ``admin_name`` as one
    in the same step. Reads only."""
    from app.models.users import ROLE_ADMIN, User

    if not firm_users.belongs(db, directory):
        return {"outcome": ALREADY, "here": "own"}
    own = _local_admins(db)
    if own:
        return {"outcome": DONE, "here": "firm", "own_admins": len(own)}
    if not admin_name:
        return {"outcome": SKIPPED, "here": "firm", "note": NEEDS_ADMIN}
    row = db.query(User).filter(User.username == admin_name).first()
    if row is not None and row.auth_source == "local":
        ok = row.is_active and row.role == ROLE_ADMIN
        if not ok:
            return {"outcome": SKIPPED, "here": "firm", "note": ADMIN_NAME_TAKEN}
    return {"outcome": DONE, "here": "firm", "own_admins": 0, "gets_admin": True}


def leave(
    db: Session,
    directory: dict,
    actor: str,
    company: dict,
    admin_name: str | None,
    admin_hash: str | None,
) -> dict:
    """Take one company out of the firm: an administrator of its own where
    it has none, every firm row turned off, the firm id taken away."""
    from app.models.users import ROLE_ADMIN, User
    from app.services.auth import bump_session_version
    from app.services.settings_service import get_setting_raw, set_setting

    if not firm_users.belongs(db, directory):
        return {"outcome": ALREADY, "here": "own"}
    if not backup(db, company["file"], "Before the firm profile was removed"):
        return {"outcome": SKIPPED, "note": NO_BACKUP}
    db.info["acting_username"] = actor
    db.info["audit_source"] = SOURCE
    firm_users.forget_grants()
    own = _local_admins(db)
    made_admin = False
    if not own:
        if not admin_name or not admin_hash:
            return {"outcome": SKIPPED, "note": NEEDS_ADMIN}
        row = db.query(User).filter(User.username == admin_name).first()
        if row is None:
            row = User(
                username=admin_name,
                display_name=admin_name.title(),
                password_hash=admin_hash,
                auth_source="local",
                role=ROLE_ADMIN,
                is_active=True,
            )
            db.add(row)
        else:
            row.auth_source = "local"
            row.password_hash = admin_hash
            row.role = ROLE_ADMIN
            row.is_active = True
            row.must_change_password = False
            row.expires_on = None
            bump_session_version(row)
        db.flush()
        made_admin = True
        own = [row]
    turned_off = 0
    for row in db.query(User).filter(User.auth_source == firm_users.FIRM).all():
        if row.is_active:
            row.is_active = False
            bump_session_version(row)
            turned_off += 1
    set_setting(db, firm_users.FIRM_ID_SETTING, "")
    if (
        get_setting_raw(db, firm_users.AUTH_PASSWORD_KEY) or ""
    ) == firm_users.NO_PASSWORD:
        # a company made under the firm had no password of its own
        set_setting(db, firm_users.AUTH_PASSWORD_KEY, own[0].password_hash)
    db.commit()
    return {
        "outcome": DONE,
        "here": "own",
        "turned_off": turned_off,
        "made_admin": made_admin,
    }


def check_run(actor: str, admin_name: str | None) -> str:
    """Start the run that says, company by company, whether the firm
    profile can be removed. Changes nothing."""
    directory = firm_store.load()
    return firm_companies.start(
        "leave-check",
        actor,
        "",
        lambda db, c: ready_to_leave(db, directory, admin_name),
    )


def _blocks(result: dict) -> bool:
    """A company that stops the removal: one that cannot be put right or
    cannot be opened now. A file that is gone stops nothing."""
    return (
        result.get("outcome") == SKIPPED
        and result.get("note") != firm_companies.MISSING
    )


def remove_run(actor: str, admin_name: str | None, admin_password: str | None) -> str:
    """Start the run that removes the firm profile. First every company is
    looked at, and if one blocks, nothing is changed anywhere. Then each
    company is backed up and taken out of the firm, and last the directory
    is moved aside."""
    from app.services.auth import hash_password

    directory = firm_store.load()
    admin_name = firm_store.clean_username(admin_name) if admin_name else None
    admin_hash = (
        hash_password(admin_password) if admin_name and admin_password else None
    )

    def work(run, companies):
        looked = []
        for company in companies:
            result = firm_companies.in_one(
                company["file"], lambda db: ready_to_leave(db, directory, admin_name)
            )
            looked.append((company, result))
        if any(_blocks(r) for _c, r in looked):
            run["refused"] = BLOCKED
            for company, result in looked:
                firm_companies.note(run, company, result)
            return
        firm_store.copy_to_backups()
        failed = False
        for company, before in looked:
            if before.get("outcome") == SKIPPED:  # the file is gone
                firm_companies.note(run, company, before)
                continue
            result = firm_companies.in_one(
                company["file"],
                lambda db, c=company: leave(
                    db, directory, actor, c, admin_name, admin_hash
                ),
            )
            failed = failed or _blocks(result)
            firm_companies.note(run, company, result)
        if failed:
            run["refused"] = (
                "Some companies could not be changed, so the firm profile is "
                "still here. Run this again."
            )
            return
        tally = firm_companies.counts(run["results"])
        firm_store.audit(
            actor,
            "companies taken out of the firm",
            "",
            {"companies": run["total"], "done": tally[DONE], "skipped": tally[SKIPPED]},
        )
        aside = firm_store.set_aside(actor)
        run["removed"] = aside.name if aside is not None else True

    return firm_companies.start("leave", actor, "", work=work)
