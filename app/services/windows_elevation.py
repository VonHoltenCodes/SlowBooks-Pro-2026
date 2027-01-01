# ============================================================================
# The Windows side of "Serve this office from this computer" (#1961)
#
# The one place that talks to Windows for app/services/office_serving.py:
# where Program Files and System32 are (asked of Windows, not read from an
# environment variable, which the person's own programs can set), whether
# the Windows account is an administrator's, and the permission prompt
# itself (ShellExecuteEx with the "runas" verb), waited on to its exit code.
#
# Nothing here decides anything or builds a command line: it is handed a
# program and its parameters and starts exactly that. It is imported only on
# Windows, by the desktop launcher's window process.
#
# NEVER RUN AGAINST WINDOWS BY THIS REPOSITORY'S TESTS: they run on Linux,
# where none of these calls exist. tests/test_office_serving_1961.py runs
# this file's own Python against a made-up Windows, and everything around it
# with a stand-in; the checks a Windows computer has to make are listed at
# the top of that test file.
# ============================================================================

from __future__ import annotations

import os
from pathlib import Path

ERROR_CANCELLED = 1223  # the person said No at the prompt, or closed it


class Windows:
    """What office_serving asks of this computer."""

    def _known_folder(self, d1: int, d2: int, d3: int, d4: tuple) -> Path:
        """A folder by Windows' own id for it (SHGetKnownFolderPath)."""
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        folder = GUID(d1, d2, d3, (ctypes.c_ubyte * 8)(*d4))
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        ole32 = ctypes.WinDLL("ole32")
        get = shell32.SHGetKnownFolderPath
        get.argtypes = [
            ctypes.POINTER(GUID),
            wintypes.DWORD,
            wintypes.HANDLE,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        get.restype = ctypes.c_long
        ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        found = ctypes.c_void_p()
        if get(ctypes.byref(folder), 0, None, ctypes.byref(found)) != 0:
            raise OSError("Windows did not say where the folder is")
        try:
            return Path(ctypes.wstring_at(found.value))
        finally:
            ole32.CoTaskMemFree(found)

    def program_files(self) -> Path:
        """C:\\Program Files, for this 64-bit process (FOLDERID_ProgramFiles)."""
        return self._known_folder(
            0x905E63B6, 0xC1BF, 0x494E, (0xB2, 0x9C, 0x65, 0xB7, 0x32, 0xD3, 0xD2, 0x1A)
        )

    def served_before(self) -> bool:
        """The folder a serving computer keeps its books under is there
        (C:\\ProgramData\\SlowBooksPro, FOLDERID_ProgramData). What is in it
        is the administrators' to read, so this is all that can be told."""
        try:
            home = self._known_folder(
                0x62AB5D82,
                0xFDC1,
                0x4DC3,
                (0xA9, 0xDD, 0x07, 0x0D, 0x1D, 0x49, 0x5D, 0x97),
            )
            return (home / "SlowBooksPro").is_dir()
        except OSError:
            return False

    def system_directory(self) -> Path:
        """C:\\Windows\\System32 (GetSystemDirectoryW)."""
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get = kernel32.GetSystemDirectoryW
        get.argtypes = [wintypes.LPWSTR, wintypes.UINT]
        get.restype = wintypes.UINT
        buffer = ctypes.create_unicode_buffer(260)
        length = get(buffer, 260)
        if not 0 < length < 260:
            raise OSError("Windows did not say where its system folder is")
        return Path(buffer.value)

    def real_path(self, path: Path) -> Path:
        """The file a path leads to, links and junctions followed."""
        return Path(os.path.realpath(str(path)))

    def is_file(self, path: Path) -> bool:
        return Path(path).is_file()

    def account_kind(self) -> str:
        """ "administrator" when the Windows account signed in is one of
        this computer's administrators (the prompt then asks that same
        account to say yes), "standard" when it is not (the prompt asks for
        another account's name and password)."""
        import ctypes
        from ctypes import wintypes

        TOKEN_QUERY = 0x0008
        TOKEN_ELEVATION_TYPE = 18  # TokenElevationType
        LIMITED, FULL = 3, 2
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        advapi32.OpenProcessToken.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.HANDLE),
        ]
        advapi32.OpenProcessToken.restype = wintypes.BOOL
        advapi32.GetTokenInformation.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        advapi32.GetTokenInformation.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(
            kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)
        ):
            return "standard"
        try:
            kind = wintypes.DWORD()
            size = wintypes.DWORD()
            if not advapi32.GetTokenInformation(
                token,
                TOKEN_ELEVATION_TYPE,
                ctypes.byref(kind),
                ctypes.sizeof(kind),
                ctypes.byref(size),
            ):
                return "standard"
        finally:
            kernel32.CloseHandle(token)
        if kind.value in (LIMITED, FULL):
            # an administrator's account, with or without its full rights now
            return "administrator"
        # one token only: an administrator with the prompt turned off, or a
        # standard account
        shell32 = ctypes.WinDLL("shell32")
        shell32.IsUserAnAdmin.restype = wintypes.BOOL
        return "administrator" if shell32.IsUserAnAdmin() else "standard"

    def run_elevated(
        self, program: Path, parameters: str, wait_seconds: float
    ) -> tuple[str, int]:
        """Start ``program`` with ``parameters`` as an administrator, with
        no window of its own, and wait for it. Windows shows its permission
        prompt. Returns ("exited", exit code), ("declined", 0) when the
        person said no, ("timeout", 0) when it was still running after
        ``wait_seconds``, or ("failed", Windows' error number) when it could
        not be started at all."""
        import ctypes
        from ctypes import wintypes

        class SHELLEXECUTEINFOW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("fMask", wintypes.ULONG),
                ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR),
                ("lpFile", wintypes.LPCWSTR),
                ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR),
                ("nShow", ctypes.c_int),
                ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p),
                ("lpClass", wintypes.LPCWSTR),
                ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD),
                ("hIconOrMonitor", wintypes.HANDLE),
                ("hProcess", wintypes.HANDLE),
            ]

        SEE_MASK_NOCLOSEPROCESS = 0x00000040
        SEE_MASK_NOASYNC = 0x00000100
        SEE_MASK_FLAG_NO_UI = 0x00000400
        SW_HIDE = 0
        WAIT_OBJECT_0, WAIT_TIMEOUT = 0x0, 0x102

        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        ole32 = ctypes.WinDLL("ole32")
        shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
        shell32.ShellExecuteExW.restype = wintypes.BOOL
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.GetExitCodeProcess.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(wintypes.DWORD),
        ]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        ole32.CoInitializeEx.restype = ctypes.c_long

        info = SHELLEXECUTEINFOW()
        info.cbSize = ctypes.sizeof(SHELLEXECUTEINFOW)
        info.fMask = SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC | SEE_MASK_FLAG_NO_UI
        info.lpVerb = "runas"
        info.lpFile = str(program)
        info.lpParameters = str(parameters)
        info.lpDirectory = str(Path(program).parent)
        info.nShow = SW_HIDE

        # ShellExecuteEx wants COM on its thread (apartment threaded, no DDE);
        # the bridge calls from a thread of its own.
        com = ole32.CoInitializeEx(None, 0x2 | 0x4)
        try:
            if not shell32.ShellExecuteExW(ctypes.byref(info)):
                error = ctypes.get_last_error()
                if error == ERROR_CANCELLED:
                    return ("declined", 0)
                return ("failed", int(error))
            if not info.hProcess:
                return ("failed", 0)
            try:
                waited = kernel32.WaitForSingleObject(
                    info.hProcess, int(max(1.0, wait_seconds) * 1000)
                )
                if waited == WAIT_TIMEOUT:
                    return ("timeout", 0)
                if waited != WAIT_OBJECT_0:
                    return ("failed", int(ctypes.get_last_error()))
                code = wintypes.DWORD()
                if not kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code)):
                    return ("failed", int(ctypes.get_last_error()))
                return ("exited", int(code.value))
            finally:
                kernel32.CloseHandle(info.hProcess)
        finally:
            if com in (0, 1):  # S_OK, S_FALSE: this call's to undo
                ole32.CoUninitialize()
