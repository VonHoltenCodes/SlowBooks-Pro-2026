# ============================================================================
# Install updates automatically (#1991): more than one copy of the desktop
# app.
#
# The app's own lock is one per data folder, so two windows opened on two
# data folders run side by side. The update's record and its staged
# installer are one per person. Two lock files beside the record settle
# who may do what:
#
#   update-running.lock  a copy holds a share of it for as long as it runs
#                        as a window. The install step runs only in a copy
#                        that holds it alone: it gives up its share and
#                        asks for the whole; while any other copy holds a
#                        share it is refused, and nothing is installed.
#   update-work.lock     held whole, for as long as the work takes, by the
#                        one copy that is working on the download or at
#                        its install step. The download is the work of
#                        the app's server, a process of its own that
#                        cannot ask for the first file whole (its own
#                        window holds a share), hence the second file.
#
# These are the system's own locks on an open file (flock; LockFileEx on
# Windows), gone the moment the process ends however it ends, so a copy
# that crashed holds nothing. Nothing here waits and nothing raises: a
# lock that cannot be made or taken is "not held", which every caller
# reads as "not this time".
# ============================================================================

from __future__ import annotations

import os
import sys
from pathlib import Path

RUNNING = "update-running.lock"
WORK = "update-work.lock"


if sys.platform == "win32":  # pragma: no cover - Windows only
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class _Overlapped(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_void_p),
            ("InternalHigh", ctypes.c_void_p),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        ]

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.LockFileEx.restype = wintypes.BOOL
    _k32.LockFileEx.argtypes = (
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(_Overlapped),
    )
    _k32.UnlockFileEx.restype = wintypes.BOOL
    _k32.UnlockFileEx.argtypes = (
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(_Overlapped),
    )
    _FAIL_IMMEDIATELY, _EXCLUSIVE = 0x1, 0x2

    def _lock(fd: int, exclusive: bool) -> None:
        """The first byte of the file, shared or whole, without waiting.
        OSError when another handle's lock is in the way."""
        flags = _FAIL_IMMEDIATELY | (_EXCLUSIVE if exclusive else 0)
        handle = msvcrt.get_osfhandle(fd)
        if not _k32.LockFileEx(handle, flags, 0, 1, 0, ctypes.byref(_Overlapped())):
            raise ctypes.WinError(ctypes.get_last_error())

    def _unlock(fd: int) -> None:
        handle = msvcrt.get_osfhandle(fd)
        if not _k32.UnlockFileEx(handle, 0, 1, 0, ctypes.byref(_Overlapped())):
            raise ctypes.WinError(ctypes.get_last_error())

else:
    import fcntl

    def _lock(fd: int, exclusive: bool) -> None:
        """Shared or whole, without waiting. OSError (BlockingIOError)
        when another open of the file holds it."""
        fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


class FileLock:
    """One open of a lock file. ``mode`` is "shared", "exclusive" or ""
    (nothing held)."""

    def __init__(self, path):
        self.path = Path(path)
        self.mode = ""
        self._fd: int | None = None

    def take(self, exclusive: bool = False) -> bool:
        """Hold a share, or the whole. False, at once, when it cannot be
        had, for whatever reason. Changing from one to the other lets go
        first, so a refused change leaves nothing held: the caller takes
        again what it wants to keep."""
        want = "exclusive" if exclusive else "shared"
        if self.mode == want:
            return True
        try:
            if self._fd is None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.is_symlink():
                    return False
                flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
                # never inherited by the app's server or the installer:
                # Python opens files so on both systems
                self._fd = os.open(self.path, flags, 0o600)
            if self.mode:
                self.mode = ""
                _unlock(self._fd)
            _lock(self._fd, exclusive)
        except OSError:
            return False
        self.mode = want
        return True

    def release(self) -> None:
        """Let go and close. Closing the file is what lets go."""
        fd, self._fd, self.mode = self._fd, None, ""
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass


class Copies:
    """This copy of the desktop app among the copies this person has
    running, for the launcher."""

    def __init__(self, home):
        self.running = FileLock(Path(home) / RUNNING)
        self.work = FileLock(Path(home) / WORK)

    def here(self) -> bool:
        """This copy is about to run as a window: its share, held until
        the process ends. False when it could not be had (a copy is at its
        install step, or the folder cannot be written): this copy then
        installs nothing itself."""
        return self.running.take()

    def alone(self) -> bool:
        """Whether this is the only copy running, asked before the install
        step. True holds everything until ``share_again`` or the end of the
        process, so no copy started meanwhile gets a share and no copy's
        server starts on the download. A copy that never got its share is
        never alone."""
        if self.running.mode == "exclusive" and self.work.mode == "exclusive":
            return True
        if self.running.mode != "shared":
            return False
        if self.running.take(exclusive=True) and self.work.take(exclusive=True):
            return True
        self.share_again()
        return False

    def share_again(self) -> None:
        """The install step is over and this copy runs on (its window is
        about to open, or another copy was found): back to a share."""
        self.work.release()
        self.running.take()

    def gone(self) -> None:
        self.work.release()
        self.running.release()
