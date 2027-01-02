# ============================================================================
# The desktop app's own window on a firm's install (#1961).
#
# The window used to open one company at a time: the launcher showed its
# list of company files before anyone had signed in, started a server for
# the one chosen, and went back to the list for the next. On an install with
# a firm profile that named every client to whoever opened the app, and
# asked for the firm password again at every switch. A firm's install now
# works in the window the way a served install does: the window opens on the
# firm's sign-in page, one server serves every company on the install's
# list, and a person switches between the companies they are in from the top
# bar.
#
# What makes a server "the window serving a firm" is three things together,
# all of them the launcher's doing for its own window and nobody else's:
#
#   * SLOWBOOKS_DESKTOP=1 and no SLOWBOOKS_SERVER_MODE (a loopback server:
#     the launcher binds such a server to 127.0.0.1 and nowhere else);
#   * this run's window secret (app/services/desktop_window.py), which only
#     a server started for the window is given;
#   * SLOWBOOKS_FIRM_WINDOW=1, which the launcher sets when it starts the
#     window's server on the firm's home file instead of on one company.
#
# It is NOT Server Edition and sets none of what SLOWBOOKS_SERVER_MODE
# means: no port is opened to the network, the page keeps the window's
# content policy, updates and the backup at close stay the desktop's, and
# Serve this office from this computer is offered as in any window.
#
# The home file. A server needs a database to start on, and a firm needs no
# company to exist ("firm first, companies after"). So the window's server
# starts on a company file that is nobody's: <data dir>/firm-home/home.db,
# at this build's schema, never on the company list, never signed in to,
# never set up. Every company is then "another company this server serves"
# (app/services/served_companies.py), none of them special, and a firm with
# no company yet has a server to sign in to.
# ============================================================================

from __future__ import annotations

import logging
import os
from pathlib import Path

from app.config import DATABASE_URL

logger = logging.getLogger(__name__)

ENV = "SLOWBOOKS_FIRM_WINDOW"
# Companies encrypted under a key of their own (#290) that someone unlocked
# at this window during this run: {"file.db": "<hex key>"}, handed to the
# server child in its environment by the launcher, the way it hands one
# company's key to the server of one company. Never written anywhere.
KEYS_ENV = "SLOWBOOKS_FIRM_WINDOW_KEYS"
# When this run of the app began, by the launcher's clock in whole seconds:
# what tells one run from another. A sign-in from another run is asked for
# again (left_before_this_run below).
SINCE_ENV = "SLOWBOOKS_FIRM_WINDOW_SINCE"
HOME_FOLDER = "firm-home"
HOME_FILE = "home.db"

NOT_A_COMPANY = (
    "This is the firm's own sign-in, not a company: a firm administrator "
    "adds a company after signing in."
)


def on() -> bool:
    """Whether this server is the desktop window's, serving a firm's
    install: every company on the list, on this computer only."""
    if os.environ.get(ENV) != "1":
        return False
    if os.environ.get("SLOWBOOKS_DESKTOP") != "1":
        return False
    if os.environ.get("SLOWBOOKS_SERVER_MODE") == "1":
        return False
    from app.services import desktop_window

    if not desktop_window.has_secret():
        return False
    return DATABASE_URL.startswith("sqlite:///") and ":memory:" not in DATABASE_URL


def since() -> int | None:
    """When this run of the app began, in the window serving a firm; None
    anywhere else, and when the launcher gave no time that can be read."""
    if not on():
        return None
    try:
        began = int(os.environ.get(SINCE_ENV, ""))
    except ValueError:
        return None
    return began if began > 0 else None


# The run of the app a sign-in was last seen in, kept in the session.
SESSION_RUN_KEY = "window_run"


def left_before_this_run(session) -> bool:
    """Whether a sign-in belongs to an earlier run of the app.

    The window on a firm's install is on the computer that holds every
    client's books, and its sign-in outlived the app: the next person to
    start it was the last one, a firm administrator included, and a start
    after quitting on "Your recovery codes" showed a new set of codes with
    no password asked (2.35.0-rc.1 round 2). Here every start of the app
    asks for the sign-in. Starting the window's server again during a run
    (a backup opened as a company, a company unlocked) does not: the run is
    the launcher's, not the server's.

    A sign-in is marked with the run it is first seen in, here, so no way
    of signing in has to remember to; one marked with another run is from
    before this start. One with no mark was made a moment ago (or by a
    build from before the mark, once) and is marked now."""
    began = since()
    if began is None or not isinstance(session, dict):
        return False
    mark = session.get(SESSION_RUN_KEY)
    if mark == began:
        return False
    if mark is not None:
        return True
    session[SESSION_RUN_KEY] = began
    return False


def home_path(data_dir: Path | None = None) -> Path:
    from app.services import company_service

    return (data_dir or company_service.data_dir()) / HOME_FOLDER / HOME_FILE


def home_url(data_dir: Path | None = None) -> str:
    return "sqlite:///" + home_path(data_dir).as_posix()


def on_home() -> bool:
    """Whether the request works in the home file: the company "the server
    was started for" in the window serving a firm, which is no company."""
    if not on():
        return False
    from app.database import served_company, started_company_file

    chosen = served_company()
    return chosen is None or chosen == started_company_file()


def ensure_home(data_dir: Path | None = None) -> Path:
    """Make the home file if it is not there: a copy of the install's blank
    company file where one can be had (the same file a new company starts
    as), else migrated from nothing. Called by the launcher, which then
    brings it to this build's schema as it does any file it starts a server
    on. Nothing of any company is in it, and it is never seeded."""
    path = home_path(data_dir)
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from app.services import blank_company

        if blank_company.start_file(path):
            return path
    except Exception:
        logger.exception("The firm's home file was not started from the blank file")
    return path


# ---------------------------------------------------------------------------
# A company encrypted under a key of its own (#290)
#
# A served install opens every company with the install's one key and says
# of any other "encrypted under its own key". The desktop's encryption IS a
# key per company, kept in that company's keyring and unwrapped by one of
# its administrators' passwords or its recovery key. The list of company
# files used to ask for that before it opened the company. In the window
# serving a firm nobody is asked before the sign-in (that would name the
# company), so a firm administrator unlocks it after: Settings, Firm, the
# firm's companies, Unlock, with that company's administrator sign-in or
# recovery key. The launcher checks it, keeps the key in its own memory
# for this run, and restarts its server with the key in hand. Closing the
# app forgets it.
# ---------------------------------------------------------------------------


def unlocked_keys() -> dict[str, bytes]:
    if not on():
        return {}
    import json

    try:
        given = json.loads(os.environ.get(KEYS_ENV) or "{}")
    except ValueError:
        return {}
    out = {}
    if isinstance(given, dict):
        for name, value in given.items():
            try:
                out[str(name)] = bytes.fromhex(value)
            except (TypeError, ValueError):
                continue
    return out


def key_for(filename: str | None) -> bytes | None:
    """The key a company this server serves is opened with: the one someone
    unlocked it with at this window, else the install's own (which the
    desktop seldom has)."""
    from app.services import company_file

    if filename and on():
        key = unlocked_keys().get(filename)
        if key is not None:
            return key
    return company_file.install_key()


def key_resolver(filename: str | None):
    """key_for as the callable create_sqlite_engine takes."""
    return lambda: key_for(filename)
