# ============================================================================
# Automatic updates (#1991): what this install is, and whether it is offered
#
# "Install updates automatically" is offered in three places, each in its
# own way, and nowhere else:
#
#   a Windows Server Edition host   "overnight": the server updates itself
#                                    in its window, when it is quiet
#   the Windows desktop app          "at-close": installed when the app is
#                                    closed (an install for one person), or
#                                    "at-close-ask": prepared, then the
#                                    person is asked, because an install for
#                                    everyone needs Windows' permission prompt
#   the macOS desktop app            "mac-prepare": downloaded and verified,
#                                    then the disk image is opened
#
# Everywhere else the Settings screen shows one sentence that says how that
# install is updated. ``detect`` decides, from facts handed to it; the
# Windows facts come through auto_update_windows, and a stand-in in tests.
# ============================================================================

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from app.services import auto_update

MODES = ("overnight", "at-close", "at-close-ask", "mac-prepare")

NOT_WINDOWS_SERVER = (
    "Server Edition updates itself on Windows only; on this computer, "
    "install the new version from the download page."
)
SERVER_NOT_ALL_USERS = (
    "This server's copy of SlowBooks Pro was not installed for all users of "
    "this computer, so it cannot update itself; run the installer, choose all "
    "users, then run serveredition-install.ps1 again."
)
SERVER_NOT_THE_TASK = (
    "This server was not started by the SlowBooksProServer startup task, so "
    "it cannot update itself; run serveredition-install.ps1 to set that up."
)
SERVER_FOLDER_OPEN = (
    "The folder this server keeps its update files in is open to accounts "
    "other than SYSTEM and Administrators, so the server will not update "
    "itself from it; run serveredition-install.ps1 again to restrict it."
)
NOT_INSTALLED = (
    "This copy of SlowBooks Pro was not put in by the installer, so it is "
    "updated by downloading the new version from the download page."
)


@dataclass(frozen=True)
class Install:
    kind: str  # "server", "desktop" or ""
    mode: str  # one of MODES, or "" when it is not offered
    reason: str  # when it is not offered: the one sentence that says why
    places: auto_update.Places | None = None

    @property
    def offered(self) -> bool:
        return self.mode != ""


def _no(kind: str, reason: str) -> Install:
    return Install(kind=kind, mode="", reason=reason)


def detect(
    *,
    platform: str,
    frozen: bool,
    desktop: bool,
    server_mode: bool,
    exe_dir: Path | None,
    docker: bool = False,
    win=None,
    environ=None,
    user_home: Path | None = None,
) -> Install:
    """What this install is. ``win`` answers for Windows
    (auto_update_windows, or a stand-in)."""
    if not desktop:
        # Docker, or a plain server run from the source
        return _no("", auto_update.HOW_DOCKER if docker else auto_update.HOW_SOURCE)
    kind = "server" if server_mode else "desktop"
    if not frozen:
        return _no(kind, auto_update.HOW_SOURCE)
    if platform.startswith("linux"):
        return _no(kind, auto_update.HOW_LINUX)
    if kind == "server":
        if platform != "win32":
            return _no(kind, NOT_WINDOWS_SERVER)
        if win.install_mode(exe_dir) != "all-users":
            return _no(kind, SERVER_NOT_ALL_USERS)
        if not win.running_as_system() or not win.task_exists(win.SERVER_TASK):
            return _no(kind, SERVER_NOT_THE_TASK)
        home = auto_update.home_for("server", platform, program_data=win.program_data())
        if home is None:
            return _no(kind, SERVER_FOLDER_OPEN)
        # made private when the choice is first saved; one already there
        # must be private now
        if os.path.lexists(home) and win.folder_problem(home):
            return _no(kind, SERVER_FOLDER_OPEN)
        return Install(kind, "overnight", "", auto_update.Places(home))
    home = auto_update.home_for(
        "desktop", platform, environ=environ, user_home=user_home
    )
    if platform == "darwin":
        return Install(kind, "mac-prepare", "", auto_update.Places(home))
    if platform != "win32" or home is None:
        return _no(kind, auto_update.HOW_LINUX)
    installed = win.install_mode(exe_dir)
    if installed == "per-user":
        return Install(kind, "at-close", "", auto_update.Places(home))
    if installed == "all-users":
        return Install(kind, "at-close-ask", "", auto_update.Places(home))
    return _no(kind, NOT_INSTALLED)


_found: Install | None = None


def _folder_now(found: Install, win) -> Install:
    """``found`` as the server's update folder stands this minute. Who may
    write to that folder can change while the server runs, and saving the
    choice looks at it as it is, so the Settings screen does too."""
    if found.kind != "server" or not found.offered or found.places is None:
        return found
    home = found.places.home
    try:
        if os.path.lexists(home) and win.folder_problem(home):
            return _no("server", SERVER_FOLDER_OPEN)
    except Exception:
        return _no("server", SERVER_FOLDER_OPEN)
    return found


def this_install() -> Install:
    """What the running copy is, asked once in the life of the process (the
    answers do not change while it runs, and two of them start a program).
    The one answer that can change, who may write to a server's update
    folder, is asked every time."""
    global _found
    win = None
    if sys.platform == "win32":
        from app.services import auto_update_windows as win
    if _found is not None and _found.reason == SERVER_FOLDER_OPEN:
        _found = None  # it may have been restricted since: ask again
    if _found is None:
        try:
            _found = detect(
                platform=sys.platform,
                frozen=bool(getattr(sys, "frozen", False)),
                desktop=os.environ.get("SLOWBOOKS_DESKTOP") == "1",
                server_mode=os.environ.get("SLOWBOOKS_SERVER_MODE") == "1",
                exe_dir=Path(sys.executable).resolve().parent,
                docker=os.path.exists("/.dockerenv"),
                win=win,
            )
        except Exception:
            # a question Windows could not answer is "not offered", never
            # an error on the Settings screen
            _found = _no("", NOT_INSTALLED)
    return _folder_now(_found, win)


def forget() -> None:
    """Tests: ask again."""
    global _found
    _found = None


def how_it_works(install: Install, hour: int = auto_update.DEFAULT_HOUR) -> str:
    """What will happen, and when, in the words the Settings screen shows
    under the choice."""
    days = auto_update.WAIT.days
    if install.mode == "overnight":
        start = clock_hour(hour)
        end = clock_hour((hour + auto_update.WINDOW_HOURS) % 24)
        return (
            f"When this is on, this server looks for a new version between {start} and "
            f"{end}, by its own clock. {days} days after it first sees one, it "
            "downloads the installer and checks it the way Update now does, "
            "waits until nobody has been signed in and working for "
            f"{auto_update.QUIET_SECONDS // 60} minutes, makes a backup of every "
            "company, installs the new version and starts again. It is away for "
            "a few minutes. If it is never quiet in those hours it tries the "
            "next night. Whatever happens is written to each company's Audit "
            "Log and told to the next administrator who signs in."
        )
    if install.mode == "at-close":
        return (
            f"When this is on, {days} days after SlowBooks Pro first sees a new version "
            "it downloads the installer in the background and checks it the "
            "way Update now does. The next time you close SlowBooks Pro it "
            "makes a backup of every company and installs the new version, "
            "with no windows; you open SlowBooks Pro again when you next need "
            "it. If that was missed, it installs when SlowBooks Pro is next "
            "opened, then opens."
        )
    if install.mode == "at-close-ask":
        return (
            f"When this is on, {days} days after SlowBooks Pro first sees a new version "
            "it downloads the installer in the background and checks it the "
            "way Update now does. SlowBooks Pro is installed for everyone on "
            "this computer, so Windows asks for an administrator's permission "
            "for each update: when you close SlowBooks Pro it asks whether to "
            "install now, makes a backup of every company, and Windows then "
            "shows its prompt."
        )
    if install.mode == "mac-prepare":
        return (
            f"When this is on, {days} days after SlowBooks Pro first sees a new version "
            "it downloads the disk image in the background and checks it the "
            "way Update now does. When you next close SlowBooks Pro it makes "
            "a copy of every company file, opens the disk image in the Finder "
            "and asks you to drag SlowBooks Pro to Applications. Nothing is "
            "replaced without you."
        )
    return install.reason


def clock_hour(hour: int) -> str:
    """2 -> "2:00 AM", 0 -> "12:00 AM", 14 -> "2:00 PM"."""
    hour = int(hour) % 24
    return f"{hour % 12 or 12}:00 {'AM' if hour < 12 else 'PM'}"
