# ============================================================================
# Serve this office from this computer (#1961, stage 4)
#
# On Windows the installed desktop app becomes Server Edition when an
# administrator runs scripts/windows/serveredition-install.ps1 from an
# elevated PowerShell. This module lets the app start that same script
# itself, so nobody opens PowerShell: Windows shows its permission prompt,
# the script does what it has always done (the firewall rule, the startup
# task, the books copied to the machine-wide folder), and the app says how
# it ended. "Stop serving the office" runs serveredition-uninstall.ps1 the
# same way. Nothing the scripts do is done again here.
#
# Who runs it: the desktop launcher (desktop_launcher.py), in the window's
# own process, in the signed-in person's Windows session, because only
# there can Windows show its prompt. The server (app/routes/office_serving.py)
# checks who is asking and writes the audit line; it hands the window's page
# a short-lived ticket, made with this run's window secret, which the
# launcher checks before it does anything.
#
# What is asked of Windows is fixed:
#
#   <System32>\WindowsPowerShell\v1.0\powershell.exe
#       -NoProfile -NonInteractive -ExecutionPolicy Bypass
#       -File "<install folder>\_internal\scripts\windows\<script>"
#       -FromApp -KeepProcessId <this window's process id>
#
# The script is one of two names below, found under this program's own
# folder. The only thing that varies is the process id, an integer this
# process reads from the operating system. Nothing from a request, a
# company file, a setting or a text box reaches the command line, and the
# port is the scripts' own default.
#
# The shipped scripts carry no signature (the Windows build signs .exe,
# .dll and .pyd files only), so there is no signature to check. What keeps
# the script the one that shipped is where it sits: the app serves an
# office only from a copy installed for all users, under Program Files,
# where only an administrator can change a file. That is also what makes
# the startup task safe: it runs SlowBooksPro.exe as SYSTEM, and a copy
# installed for one user sits in a folder that user can write to.
#
# Everything that touches Windows itself (the prompt, Program Files, the
# account) is in app/services/windows_elevation.py; here it is an object
# the caller passes in, so every decision below is tested without Windows.
# ============================================================================

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PureWindowsPath

# The scripts' own default port. Not a choice here.
SERVE_PORT = 3001
LOCAL_ADDRESS = f"http://localhost:{SERVE_PORT}"

INSTALL_SCRIPT = "serveredition-install.ps1"
UNINSTALL_SCRIPT = "serveredition-uninstall.ps1"
# Where the build puts them, under the folder SlowBooksPro.exe is in
# (packaging/windows/SlowBooksPro.spec).
SCRIPTS_UNDER_INSTALL = ("_internal", "scripts", "windows")
POWERSHELL_UNDER_SYSTEM = ("WindowsPowerShell", "v1.0", "powershell.exe")

GUIDE_URL = "https://www.slowbookspro.com/docs/server-edition/"

# Where the script keeps the served books and its log (its own defaults).
SERVER_BOOKS = r"C:\ProgramData\SlowBooksPro\data"
INSTALL_LOG = r"C:\ProgramData\SlowBooksPro\serveredition-install.log"
SERVER_LOG = r"C:\ProgramData\SlowBooksPro\data\launcher.log"

# A note the launcher leaves in the desktop data folder when serving starts:
# the day its own copies of the books stopped being the ones in use.
MARKER_NAME = "office-serving.json"

# How long the window waits for the script. It copies the books, so a large
# company on a slow disk takes a while; the server's own start is a minute.
START_WAIT_SECONDS = 30 * 60
STOP_WAIT_SECONDS = 5 * 60

TICKET_SECONDS = 120
ACTION_SERVE = "serve"

# --- what the person reads ---------------------------------------------------

WHAT_WILL_HAPPEN = (
    "This computer will run SlowBooks Pro whenever it is on, before anyone "
    "signs in to Windows.",
    "The books are copied to a folder only this computer's administrators "
    f"can read ({SERVER_BOOKS}). Your own copies stay where they are and are "
    "no longer the ones in use.",
    "Other computers on the office network open SlowBooks Pro in a browser, "
    "at an address shown here when it is done. Nothing is installed on them.",
    "Windows will ask for permission once.",
    "This window then closes, and on this computer you use SlowBooks Pro in "
    f"your browser at {LOCAL_ADDRESS}.",
)

WHAT_STOPPING_DOES = (
    "Other computers can no longer open SlowBooks Pro from this one, and it "
    "no longer starts with Windows.",
    f"The books the office worked in stay in {SERVER_BOOKS}, readable by "
    "this computer's administrators. Nothing is deleted.",
    "The desktop app on this computer opens the copies in your own folder, "
    "which are as they were on the day serving started. Make a backup of "
    "each company first (Settings, Backups) if you will carry on working "
    "here: a backup can be opened from the desktop app's first screen.",
    "Windows will ask for permission once.",
)

SERVED_BEFORE_WARNING = (
    "This computer has served an office before. If its books are still in "
    f"{SERVER_BOOKS}, those are the books that will be served, and the "
    "companies open here will not be copied over them."
)

ELSEWHERE = {
    "darwin": (
        "The Mac app is for one person at this computer. An office is served "
        "from a Windows computer with SlowBooks Pro installed for all users, "
        "or from the Docker install, which runs on a Mac too; everyone then "
        "opens SlowBooks Pro in a browser. There is no script to run here. "
        "The guide has the steps."
    ),
    "linux": (
        "On Linux an office is served by the Docker install: everyone opens "
        "SlowBooks Pro in a browser, and there is no script to run. The "
        "guide has the steps."
    ),
}

NOT_THIS_WINDOW = (
    "Serving the office is started from the SlowBooks Pro desktop app on the "
    "computer that will serve, so that Windows can ask for permission there."
)
ALREADY_SERVED = "This computer already serves the office."
ONLY_ADMIN = (
    "Only an administrator signed in to SlowBooks Pro can serve the office "
    "from this computer."
)
NOT_FOR_ALL_USERS = (
    "SlowBooks Pro is installed for you only on this computer. Serving the "
    "office needs it installed for all users, in Program Files, because it "
    "then runs whenever the computer is on. Uninstall SlowBooks Pro in "
    "Windows' Settings (your books stay where they are), run the SlowBooks "
    'Pro installer and choose "Install for all users" (it asks for an '
    "administrator's password), then open SlowBooks Pro and come back here. "
    "The installer keeps a copy the way it was installed, so it has to be "
    "uninstalled first."
)
NOT_INSTALLED = (
    "Serving the office is offered in the installed SlowBooks Pro app for "
    "Windows. This copy was not installed by the installer."
)
SCRIPT_MISSING = (
    "A file SlowBooks Pro needs for this is missing from the program folder. "
    "Run the SlowBooks Pro installer again, then try once more."
)
OTHER_DATA_FOLDER = (
    "This copy of SlowBooks Pro keeps its books in a folder of its own "
    "choosing, which the set-up would not find. The guide has the steps for "
    "serving by hand."
)
STANDARD_ACCOUNT = (
    "Your Windows account is not an administrator of this computer. Windows "
    "would ask for an administrator's name and password, and the set-up "
    "would then look for the books in that administrator's folder, not "
    "yours, so the office would be served without them. Ask this computer's "
    "administrator to do this from their own Windows account with the books "
    "in it, or to follow the guide."
)
ENCRYPTED_BOOKS = (
    "A company here is encrypted under a recovery key, and a computer that "
    "serves an office cannot open such a file: nobody is at it to type the "
    "key when it starts. Turn encryption off first (Settings, Company File "
    "Encryption), serve the office, then turn it on again there. The guide "
    "says how."
)
SIGN_IN_FIRST = (
    "Open a company and sign in as an administrator, then choose Settings, "
    "Users and security, Serve the office."
)
DECLINED = "Windows was not given permission, so nothing was changed."
COULD_NOT_ASK = (
    "Windows could not show its permission prompt, so nothing was changed. "
    "The guide has the steps for serving by hand."
)
STILL_WORKING = (
    "The set-up has not finished after half an hour. It may still be "
    f"copying the books. When it is done, open {LOCAL_ADDRESS} in a browser "
    f"on this computer; what it did is in {INSTALL_LOG}, which an "
    "administrator can read."
)
SERVING = "This computer now serves the office."
STOPPED = "This computer no longer serves the office."
STOP_DECLINED = DECLINED
STOP_NOT_DONE = (
    "Windows ran the step, but SlowBooks Pro is still being served from this "
    "computer. The guide has the steps for stopping it by hand."
)
NOT_SERVING = "This computer is not serving the office."
TRIAL_SERVING = (
    "This copy is serving the network because it was started by hand "
    "(--serve-lan), with the books of the Windows account that started it. "
    "To stop it, end SlowBooksPro.exe in Task Manager or sign out of Windows. "
    "To serve the office for good, stop it, open SlowBooks Pro and choose "
    "Serve this office from this computer."
)

# The install script's exit codes when it is started with -FromApp (its own
# header lists them). 0, 2, 4 and 6 are a server that is up.
KEPT_SERVER_BOOKS = 2
PUBLIC_NETWORK = 4
_FAILURES = {
    10: (
        "SlowBooksPro.exe was not found beside the set-up's own files, so "
        "nothing was changed. Run the SlowBooks Pro installer again, then "
        "try once more."
    ),
    11: NOT_FOR_ALL_USERS,
    12: (
        f"The books' folder could not be restricted to this computer's "
        f"administrators, so the server was not started. What Windows said "
        f"is in {INSTALL_LOG}, which an administrator can read."
    ),
    13: (
        "The server was set up but did not answer within a minute, so the "
        "set-up took its startup task and its firewall rule away again: "
        "nothing is serving the office, now or at the next start of "
        f"Windows. The reason is in {SERVER_LOG}; the set-up's own steps "
        f"are in {INSTALL_LOG}. An administrator can read both."
    ),
    15: (
        "The server did not answer within a minute. Its startup task, "
        "SlowBooksProServer, and its firewall rule are still on this "
        "computer (the task was here before this set-up, or could not be "
        "removed), so the server may start answering later, or at the next "
        f"start of Windows. The reason is in {SERVER_LOG}; the set-up's own "
        f"steps are in {INSTALL_LOG}. An administrator can read both, and "
        "the guide has the steps for removing the task by hand."
    ),
}
_FAILED = (
    "The set-up stopped at a step that failed. What it did and where it "
    f"stopped is in {INSTALL_LOG}, which an administrator can read. Nothing "
    "is deleted by the set-up: your own copies of the books are where they "
    "were."
)
KEPT_BOOKS_NOTE = (
    "This computer had served an office before, and the books already in "
    f"{SERVER_BOOKS} are the ones being served. The companies you had open "
    "here were NOT copied over them. If these are the books you meant to "
    "serve, make a backup of each here first and restore it on the served "
    "copy."
)
PUBLIC_NETWORK_NOTE = (
    "Windows has this computer's network marked Public, so other computers "
    "cannot connect yet. If it is your office network, mark it Private in "
    "Windows (Settings, Network and internet, the connection's properties), "
    "then try the address from another computer."
)
SERVED_BEFORE_NOTE = (
    "This computer had served an office before, and the books already in "
    f"{SERVER_BOOKS} are being served again."
)
NEW_BOOKS_NOTE = (
    "Set the administrator password now, on this computer: until it is set, "
    "the first browser on the office network to open the address could set it."
)
SIGN_IN_AGAIN_NOTE = (
    "Sign in there with the same username and password as here. The copies "
    "in your own folder are no longer the ones in use."
)


# --- tickets -----------------------------------------------------------------
#
# The server cannot show a Windows prompt and the launcher cannot see who is
# signed in, so the server vouches for the request: a ticket only this run's
# server can make (it is keyed with the window secret, which the page never
# sees and a browser, an API token or Server Edition never has), good for two
# minutes and, in the launcher, once.


def _mac(secret: str, action: str, expires: int, nonce: str) -> str:
    message = f"office-serving|{action}|{expires}|{nonce}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def make_ticket(action: str, secret: str, now: float | None = None) -> str:
    if len(secret or "") < 32:
        raise ValueError("no window secret")
    expires = int((time.time() if now is None else now) + TICKET_SECONDS)
    nonce = secrets.token_hex(8)
    return f"{action}.{expires}.{nonce}.{_mac(secret, action, expires, nonce)}"


def ticket_is_good(
    ticket: str, action: str, secret: str, now: float | None = None
) -> bool:
    if len(secret or "") < 32 or not isinstance(ticket, str) or len(ticket) > 200:
        return False
    parts = ticket.split(".")
    if len(parts) != 4 or parts[0] != action:
        return False
    try:
        expires = int(parts[1])
    except ValueError:
        return False
    moment = time.time() if now is None else now
    if not (moment <= expires <= moment + TICKET_SECONDS + 5):
        return False
    expected = _mac(secret, action, expires, parts[2])
    return hmac.compare_digest(expected.encode("ascii"), parts[3].encode("utf-8"))


# --- this computer -----------------------------------------------------------


@dataclass(frozen=True)
class Computer:
    """What the launcher knows about the copy that is running."""

    platform: str  # sys.platform
    installed: bool  # frozen, with the installer's uninstaller beside the exe
    exe: Path  # SlowBooksPro.exe
    data_dir: Path  # where this copy keeps its books
    default_data_dir: Path  # %LOCALAPPDATA%\SlowBooksPro\data
    process_id: int  # the window's own process


def has_books(data_dir: Path) -> bool:
    """Company files where the install script looks for them (its
    Test-HasBooks): *.db in the folder or in companies\\."""
    try:
        if any(p.is_file() for p in data_dir.glob("*.db")):
            return True
        return any((data_dir / "companies").glob("*.db"))
    except OSError:
        return False


def has_recovery_key_books(data_dir: Path) -> bool:
    """A company encrypted under a recovery key keeps a keyring beside its
    file (docs/company-file-encryption.md); a server cannot open it."""
    try:
        if any(data_dir.glob("*.db.keyring")):
            return True
        return any((data_dir / "companies").glob("*.db.keyring"))
    except OSError:
        return False


def _windows_parts(path) -> tuple[str, ...]:
    return tuple(part.casefold() for part in PureWindowsPath(str(path)).parts)


def is_under(folder, path) -> bool:
    """``path`` is inside ``folder``, by Windows' rules for names (case
    ignored). Both are whole paths already resolved by the caller."""
    base, inner = _windows_parts(folder), _windows_parts(path)
    if not base or len(inner) <= len(base):
        return False
    if any(part in ("..", ".") for part in inner):
        return False
    return inner[: len(base)] == base


def script_path(exe: Path, name: str) -> Path:
    if name not in (INSTALL_SCRIPT, UNINSTALL_SCRIPT):
        raise ValueError("not one of the two scripts")
    return exe.parent.joinpath(*SCRIPTS_UNDER_INSTALL, name)


def powershell_path(system_directory: Path) -> Path:
    return system_directory.joinpath(*POWERSHELL_UNDER_SYSTEM)


def powershell_parameters(
    script: Path, process_id: int, no_desktop_books: bool = False
) -> str:
    """The whole of what PowerShell is told. ``script`` is one of the two
    shipped files under Program Files; ``process_id`` is an integer;
    ``no_desktop_books`` adds the install script's fixed switch of that
    name (the window that asks has no company, so none is brought along,
    whichever Windows account the script ends up running as)."""
    text = str(script)
    if '"' in text or "\n" in text or "\r" in text or "`" in text or "$" in text:
        raise ValueError("a path PowerShell's command line cannot carry")
    if isinstance(process_id, bool) or not isinstance(process_id, int):
        raise ValueError("the process id is a whole number")
    if not 0 < process_id < 2**32:
        raise ValueError("the process id is out of range")
    if not isinstance(no_desktop_books, bool):
        raise ValueError("no_desktop_books is yes or no")
    if no_desktop_books and script.name != INSTALL_SCRIPT:
        raise ValueError("only the install script takes -NoDesktopBooks")
    return (
        "-NoProfile -NonInteractive -ExecutionPolicy Bypass "
        f'-File "{text}" -FromApp -KeepProcessId {process_id:d}'
        + (" -NoDesktopBooks" if no_desktop_books else "")
    )


def location_refusal(computer: Computer, windows, name: str) -> str | None:
    """Why this copy cannot run the script, or None. Before Windows is asked
    for anything."""
    if computer.platform != "win32":
        return ELSEWHERE.get(computer.platform, ELSEWHERE["linux"])
    if not computer.installed:
        return NOT_INSTALLED
    if not is_under(windows.program_files(), computer.exe):
        return NOT_FOR_ALL_USERS
    script = script_path(computer.exe, name)
    # the script itself, not a link out of Program Files
    if not is_under(windows.program_files(), windows.real_path(script)):
        return SCRIPT_MISSING
    if not windows.is_file(script):
        return SCRIPT_MISSING
    if not windows.is_file(powershell_path(windows.system_directory())):
        return COULD_NOT_ASK
    return None


def start_refusal(computer: Computer, windows, probe) -> str | None:
    """Everything checked before the permission prompt for Serve."""
    refusal = location_refusal(computer, windows, INSTALL_SCRIPT)
    if refusal:
        return refusal
    if probe(SERVE_PORT) == "served":
        return ALREADY_SERVED
    books = has_books(computer.data_dir)
    if _windows_parts(computer.data_dir) != _windows_parts(computer.default_data_dir):
        return OTHER_DATA_FOLDER
    if books and has_recovery_key_books(computer.data_dir):
        return ENCRYPTED_BOOKS
    if books and windows.account_kind() != "administrator":
        return STANDARD_ACCOUNT
    return None


def addresses(computer_name: str, ips: list[str]) -> list[str]:
    out = []
    name = (computer_name or "").strip()
    if name:
        out.append(f"http://{name}:{SERVE_PORT}")
    for ip in ips or []:
        if ip and not ip.startswith(("127.", "169.254.")):
            out.append(f"http://{ip}:{SERVE_PORT}")
    return out


def _answer(state: str, message: str, **more) -> dict:
    out = {
        "state": state,
        "message": message,
        "notes": [],
        "addresses": [],
        "local_address": LOCAL_ADDRESS,
        "log": "",
        "guide": GUIDE_URL,
        # True when the company that was open in this window is closed now
        # (the script stops the window's own server before it copies)
        "window_closed_company": False,
    }
    out.update(more)
    return out


def refused(message: str) -> dict:
    return _answer("refused", message)


# PowerShell ended with none of the script's own endings, and the folder the
# script makes as it starts is not there: the script never ran (a Group
# Policy that stops PowerShell scripts does this), so there is no log.
NOT_STARTED = (
    "The set-up could not start, so nothing was changed. A policy on this "
    "computer may be stopping PowerShell scripts: whoever looks after this "
    "computer can say."
)
# The same ending on a computer that had served before: the folder was
# there already, so whether the script ran cannot be told from here.
_FAILED_OR_NOT_STARTED = (
    "The set-up stopped before it finished. If it started, what it did and "
    f"where it stopped is in {INSTALL_LOG}, which an administrator can "
    "read. If that file is not there, or is from an earlier day, the set-up "
    "could not start: a policy on this computer may be stopping PowerShell "
    "scripts. Nothing is deleted by the set-up: your own copies of the "
    "books are where they were."
)
_ENDINGS_OF_THE_SCRIPT = frozenset(
    {0, KEPT_SERVER_BOOKS, PUBLIC_NETWORK, 6, 10, 11, 12, 13, 15}
)


def not_started_result(exit_code: int, folder_before: bool, folder_after: bool):
    """The answer when PowerShell's ending is none the script names and the
    script may never have run; None when the ending is the script's own, or
    its folder appeared (it ran, and its log has what happened)."""
    if exit_code in _ENDINGS_OF_THE_SCRIPT:
        return None
    if not folder_after:
        return _answer("failed", NOT_STARTED, log="", window_closed_company=False)
    if folder_before:
        return _answer(
            "failed",
            _FAILED_OR_NOT_STARTED,
            log=INSTALL_LOG,
            window_closed_company=True,
        )
    return None


def install_result(exit_code: int, had_books: bool, office: list[str]) -> dict:
    """What the install script's exit code means, in words."""
    if exit_code in (0, KEPT_SERVER_BOOKS, PUBLIC_NETWORK, 6):
        notes = []
        kept = bool(exit_code & KEPT_SERVER_BOOKS)
        if kept:
            notes.append(KEPT_BOOKS_NOTE if had_books else SERVED_BEFORE_NOTE)
        if exit_code & PUBLIC_NETWORK:
            notes.append(PUBLIC_NETWORK_NOTE)
        if had_books and not kept:
            notes.append(SIGN_IN_AGAIN_NOTE)
        elif not had_books and not kept:
            notes.append(NEW_BOOKS_NOTE)
        return _answer(
            "serving",
            SERVING,
            notes=notes,
            addresses=list(office),
            log=INSTALL_LOG,
            window_closed_company=True,
        )
    message = _FAILURES.get(exit_code, _FAILED)
    # 10 and 11 stop before anything is touched; after that the script has
    # stopped this window's own server
    return _answer(
        "failed",
        message,
        log="" if exit_code in (10, 11) else INSTALL_LOG,
        window_closed_company=exit_code not in (10, 11),
    )


def start(computer: Computer, windows, probe, office: list[str]) -> dict:
    """Serve this office from this computer. The caller has already decided
    that this person may (a ticket, or a first run with no company)."""
    refusal = start_refusal(computer, windows, probe)
    if refusal:
        return refused(refusal)
    had_books = has_books(computer.data_dir)
    program = powershell_path(windows.system_directory())
    parameters = powershell_parameters(
        script_path(computer.exe, INSTALL_SCRIPT),
        computer.process_id,
        no_desktop_books=not had_books,
    )
    folder_before = bool(windows.served_before())
    outcome, exit_code = windows.run_elevated(program, parameters, START_WAIT_SECONDS)
    if outcome == "declined":
        return _answer("declined", DECLINED)
    if outcome == "timeout":
        return _answer(
            "failed", STILL_WORKING, log=INSTALL_LOG, window_closed_company=True
        )
    if outcome != "exited":
        return _answer("failed", COULD_NOT_ASK, windows_error=int(exit_code))
    result = not_started_result(
        int(exit_code), folder_before, bool(windows.served_before())
    ) or install_result(int(exit_code), had_books, office)
    result["exit_code"] = int(exit_code)  # for the launcher's log
    return result


def stop(computer: Computer, windows, probe) -> dict:
    """Stop serving the office. Windows' own prompt is the permission: the
    served books are not this process's to read, so there is nobody signed
    in to ask."""
    refusal = location_refusal(computer, windows, UNINSTALL_SCRIPT)
    if refusal:
        return refused(refusal)
    if probe(SERVE_PORT) != "served":
        return refused(NOT_SERVING)
    program = powershell_path(windows.system_directory())
    parameters = powershell_parameters(
        script_path(computer.exe, UNINSTALL_SCRIPT), computer.process_id
    )
    outcome, exit_code = windows.run_elevated(program, parameters, STOP_WAIT_SECONDS)
    if outcome == "declined":
        return _answer("declined", STOP_DECLINED)
    if outcome != "exited":
        return _answer("failed", COULD_NOT_ASK)
    if int(exit_code) != 0 or probe(SERVE_PORT) == "served":
        return _answer("failed", STOP_NOT_DONE)
    return _answer("stopped", STOPPED, notes=[WHAT_STOPPING_DOES[1]])


# --- the note in the desktop data folder ------------------------------------


def write_marker(data_dir: Path, when: datetime | None = None) -> None:
    moment = (when or datetime.now()).replace(microsecond=0)
    try:
        (data_dir / MARKER_NAME).write_text(
            json.dumps({"since": moment.isoformat(), "port": SERVE_PORT}),
            encoding="utf-8",
        )
    except OSError:
        pass  # a note only


def _marker(data_dir: Path) -> dict | None:
    try:
        data = json.loads((data_dir / MARKER_NAME).read_text(encoding="utf-8"))
        datetime.fromisoformat(str(data["since"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return data


def mark_stopped(data_dir: Path, when: datetime | None = None) -> None:
    """Serving was stopped from this window: the note keeps the day it
    started (the company list says it) and says it has ended."""
    data = _marker(data_dir)
    if data is None:
        return
    moment = (when or datetime.now()).replace(microsecond=0)
    data["stopped"] = moment.isoformat()
    try:
        (data_dir / MARKER_NAME).write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass  # a note only


def marked_as_serving(data_dir: Path) -> bool:
    """Whether this copy's note says its books were handed to the server
    and serving has not been stopped from this window since."""
    data = _marker(data_dir)
    return data is not None and not data.get("stopped")


def served_since(data_dir: Path) -> str:
    """The day this copy's books were handed to the server ("2027-01-04"),
    or "" when there is no note or it cannot be read."""
    data = _marker(data_dir)
    if data is None:
        return ""
    return datetime.fromisoformat(str(data["since"])).date().isoformat()


# --- the page the desktop window opens on ------------------------------------

PAGE_OFFICE = "office"
PAGE_WAITING = "waiting"
PAGE_COMPANIES = "companies"


def first_page(platform: str, answer: str, marked: bool) -> str:
    """Which page the desktop window opens on. ``answer`` is what the port
    said ("served", "other" or "none"); ``marked`` is this copy's note that
    its books were handed to the server.

    A computer that serves the office shows that. One that is marked as
    serving while the served books do not say so (they may still be
    starting after a restart) says that, and never opens this account's
    own copies by itself: those are as they were the day serving started,
    and are not the office's books."""
    if platform != "win32":
        return PAGE_COMPANIES
    if answer == "served":
        return PAGE_OFFICE
    return PAGE_WAITING if marked else PAGE_COMPANIES


# --- what the server says ----------------------------------------------------


def describe(
    *,
    platform: str,
    desktop: bool,
    served: bool,
    host: bool,
    window: bool,
    admin: bool,
) -> dict:
    """The Settings panel's state, from what the server itself can tell.
    Whether this copy is installed for all users is the launcher's to say
    (the window asks it); the server is not told."""
    if served and desktop:
        kind, words = "served", (ALREADY_SERVED if host else TRIAL_SERVING)
    elif not desktop:
        kind, words = "self_managed", (
            "This install is already a server: everyone opens it in a browser "
            "at this address. The guide covers users, roles and backups."
        )
    elif platform != "win32":
        kind, words = "elsewhere", ELSEWHERE.get(platform, ELSEWHERE["linux"])
    elif not window:
        kind, words = "no_window", NOT_THIS_WINDOW
    else:
        kind, words = "offered", ""
    return {
        "kind": kind,
        "message": words,
        "can_start": kind == "offered" and admin,
        "can_ask_to_stop": kind == "served" and host and admin,
        "what_will_happen": list(WHAT_WILL_HAPPEN),
        "what_stopping_does": list(WHAT_STOPPING_DOES),
        "local_address": LOCAL_ADDRESS,
        "guide": GUIDE_URL,
    }
