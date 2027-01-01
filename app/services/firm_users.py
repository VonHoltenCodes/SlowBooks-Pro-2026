# ============================================================================
# Firm staff inside a company file (#1961).
#
# The firm directory (app/services/firm_store.py) says who the firm's staff
# are and holds their one password. A company file keeps a `users` row per
# firm person with auth_source='firm': what that person's role is in THIS
# company, and whether they are in it. The row has no password of its own
# (its password_hash is "!", which no password matches, as a single sign-on
# row's is), so nothing that checks a company's own passwords can ever sign
# in as one, on this install or any other.
#
# A firm row counts only in a company that belongs to the firm on this
# install: the company's `firm_id` setting is the directory's id. A company
# file copied to another computer, or one that arrived from another firm,
# therefore has firm rows nothing signs in as; its own (local) users still
# work.
# ============================================================================

from datetime import date

from sqlalchemy.orm import Session

from app.services import firm_store

FIRM = "firm"
# What a row with no password of its own carries, as single sign-on rows do.
NO_PASSWORD = "!"
FIRM_ID_SETTING = "firm_id"
AUTH_PASSWORD_KEY = "auth_password_hash"

PASSWORD_REFUSAL = (
    "This person signs in with the firm's sign-in. A firm administrator "
    "resets the password under Firm Staff."
)
OWN_PASSWORD_REFUSAL = "Your password is the firm's: change it from the sign-in screen."
NO_LOCAL_PASSWORD = (
    "You sign in with the firm's sign-in and have no password in this "
    "company: ask an administrator who has one here to do this."
)
FIRM_FILE_SETUP_REFUSAL = (
    "This company file belongs to a firm profile, and its staff sign in on "
    "the firm's own install. It cannot be set up here."
)


def _setting(db: Session, key: str) -> str | None:
    from app.services.settings_service import get_setting_raw

    return get_setting_raw(db, key) or None


def company_firm_id(db: Session) -> str | None:
    return _setting(db, FIRM_ID_SETTING)


def belongs(db: Session, directory: dict | None = None) -> bool:
    """Whether this company belongs to the firm profile on this install."""
    try:
        directory = directory if directory is not None else firm_store.load()
    except firm_store.FirmError:
        return False
    if not directory:
        return False
    mine = company_firm_id(db)
    return bool(mine) and mine == directory.get("firm_id")


def has_firm_rows(db: Session) -> bool:
    from app.models.users import User

    return db.query(User.id).filter(User.auth_source == FIRM).first() is not None


def seed(db: Session, directory: dict) -> int:
    """Give a NEW company the firm's staff and their roles: a row for each
    person whose sign-in is on, and the firm's id. Returns how many rows
    were made; the caller commits."""
    from app.models.users import User
    from app.services.settings_service import set_setting

    taken = {name for (name,) in db.query(User.username).all()}
    made = 0
    for username, record in sorted(directory["people"].items()):
        if not record.get("is_active") or username in taken:
            continue
        db.add(
            User(
                username=username,
                display_name=record.get("display_name") or username.title(),
                password_hash=NO_PASSWORD,
                auth_source=FIRM,
                role=record.get("role"),
                is_active=True,
            )
        )
        made += 1
    set_setting(db, FIRM_ID_SETTING, directory["firm_id"])
    # The company has no password of its own to set up: what stands where
    # an operator's password would is the value no password matches, so the
    # company never shows the first-run screen to whoever reaches it, and
    # nothing that checks "the company's password" can be satisfied.
    set_setting(db, AUTH_PASSWORD_KEY, NO_PASSWORD)
    return made


def unclaimed(db: Session) -> bool:
    """A company file nobody has set up and nothing is in: no password, no
    users, no firm's id, nothing posted. The one a fresh install starts
    with; a new firm profile's first company is made of it."""
    from app.models.transactions import Transaction
    from app.models.users import User
    from app.services.auth import password_is_set

    return (
        not password_is_set(db)
        and company_firm_id(db) is None
        and db.query(User.id).first() is None
        and db.query(Transaction.id).first() is None
    )


def _not_ended(user) -> bool:
    expires_on = getattr(user, "expires_on", None)
    return expires_on is None or date.today() <= expires_on


def firm_row(db: Session, username: str, directory: dict | None = None):
    """This person's row in this company when it grants them the company:
    the company is the firm's, the row is a firm row, active and not past
    an end date. Else None. (Whether the person is still active in the
    directory is the directory's to say: firm_store.session_current.)"""
    from app.models.users import User

    username = firm_store.clean_username(username)
    if not username or not belongs(db, directory):
        return None
    user = (
        db.query(User)
        .filter(User.auth_source == FIRM, User.username == username, User.is_active)
        .first()
    )
    if user is None or not _not_ended(user):
        return None
    return user


# What a firm sign-in's session carries, beside the company's own keys.
SESSION_USER_KEY = "firm_user"
SESSION_VERSION_KEY = "firm_sv"
SESSION_FIRM_KEY = "firm_id"
# a one-time password not yet replaced: nothing opens until it is
SESSION_MUST_CHANGE_KEY = "firm_must_change"


def identity(session) -> str | None:
    """The firm person a session is signed in as, when that sign-in is
    still good against the directory as it is now: the same firm profile,
    the person in it with their sign-in on, nothing that ends sessions
    (turned off, role changed, password set) since, and not idle past the
    limit. Else None."""
    if not isinstance(session, dict):
        return None
    username = session.get(SESSION_USER_KEY)
    if not username or not isinstance(username, str):
        return None
    from app.services.auth import idle_too_long

    if idle_too_long(session):
        # left at the list of companies past the idle limit: the same end
        # as a session left idle inside one
        return None
    try:
        directory = firm_store.load()
    except firm_store.FirmError:
        return None
    if not directory or directory.get("firm_id") != session.get(SESSION_FIRM_KEY):
        return None
    if not firm_store.session_current(username, session.get(SESSION_VERSION_KEY)):
        return None
    return username


def session_ok(session, user, db: Session) -> bool:
    """Whether a signed-in session that names a firm row may go on: the
    session is that person's firm sign-in, still good in the directory,
    and the company still belongs to the firm. Asked on every request
    (app.services.auth.check_session_user), so turning a person off in the
    directory ends their open sessions in every company at once."""
    username = identity(session)
    if username is None or username != user.username:
        return False
    return belongs(db)


def still_in_firm(db: Session, user) -> bool:
    """For what outlives a session (an AI assistant connection's token made
    by this person): the company is the firm's and the directory still has
    them with their sign-in on."""
    if not belongs(db):
        return False
    try:
        record = firm_store.person(user.username)
    except firm_store.FirmError:
        return False
    return bool(record and record.get("is_active"))


def granted_companies(username: str) -> list[dict]:
    """The companies on this install this person has an active row in:
    [{"file", "name"}], by name. On a server serving several, each served
    company is asked; elsewhere the one company this server has open. A
    company that cannot be opened now is not offered."""
    import app.database as db_module
    from app.database import use_company
    from app.services import served_companies
    from app.services.company_service import by_name, current_manifest_name

    try:
        directory = firm_store.load()
    except firm_store.FirmError:
        return []
    if not directory:
        return []

    def granted(filename) -> bool:
        try:
            with use_company(filename):
                db = db_module.SessionLocal()
                try:
                    return firm_row(db, username, directory) is not None
                finally:
                    db.close()
        except Exception:
            return False

    if served_companies.enabled():
        rows = [
            {"file": r["file"], "name": r["name"] or r["file"].removesuffix(".db")}
            for r in served_companies.listed()
            if granted(r["file"])
        ]
        return by_name(rows)
    started = served_companies.started_file()
    if started is None or not granted(None):
        return []
    with use_company(None):
        name = current_manifest_name()
    return [{"file": started, "name": name or started.removesuffix(".db")}]
