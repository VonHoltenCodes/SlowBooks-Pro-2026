# ============================================================================
# Automatic updates (#1991): what is asked of Windows
#
# The small seam between the rules (auto_update, auto_update_host,
# auto_update_server) and the operating system. Each function asks Windows
# one thing and is kept short on purpose: none of it runs on the Linux CI,
# so the logic that decides lives elsewhere and is handed a stand-in for
# this module in the tests. The one part that does decide, ``sddl_problem``,
# is plain text in and text out and is tested everywhere.
#
# Nothing here takes a value from the network, a request or a company file.
# Every program is started by its full path in the Windows system folder
# (asked of Windows, not read from PATH or the environment) with a fixed
# list of arguments and no shell.
# ============================================================================

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from xml.sax.saxutils import escape as _xml

# The two accounts a Server Edition host's update files belong to, as
# Windows writes them in a security descriptor: SYSTEM (the account the
# server runs as) and the Administrators group.
SYSTEM_SID = "S-1-5-18"
ADMINISTRATORS_SID = "S-1-5-32-544"
_TRUSTED = {
    "SY": SYSTEM_SID,
    "BA": ADMINISTRATORS_SID,
    SYSTEM_SID: SYSTEM_SID,
    ADMINISTRATORS_SID: ADMINISTRATORS_SID,
}

# What a folder made here is given: owned by SYSTEM, inheritance from the
# parent cut off (P), full control for SYSTEM and Administrators on the
# folder and everything made in it (OICI), and no entry for anyone else.
PRIVATE_SDDL = "O:SYG:SYD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"

# Inno Setup's uninstall key for the AppId in packaging/windows/
# SlowBooksPro.iss (tests/test_auto_update_host_1991.py keeps them equal).
UNINSTALL_KEY = (
    r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    r"\{f67ccf1c-2072-4f4a-9102-4e3897758a97}_is1"
)
APP_PATH_VALUE = "Inno Setup: App Path"

SERVER_TASK = "SlowBooksProServer"
UPDATE_TASK = "SlowBooksProUpdate"

_SDDL = re.compile(
    r"^O:(?P<owner>[A-Z]{2}|S-[0-9-]+)"
    r"(?:G:(?:[A-Z]{2}|S-[0-9-]+))?"
    r"D:(?P<flags>[A-Z]*)(?P<aces>(?:\([^()]*\))*)"
    r"(?:S:.*)?$"
)


def sddl_problem(sddl: str) -> str:
    """Empty when a folder's security descriptor (owner and access list, in
    Windows' own text form) leaves it to SYSTEM and Administrators alone;
    otherwise what is wrong, in a few words. Strict on purpose: an owner
    that is neither, no access list at all (which is access for everyone),
    an entry that is not a plain allow, or an entry for any other account
    is a problem, whatever rights it carries."""
    match = _SDDL.match((sddl or "").strip())
    if not match:
        return "its access list could not be read"
    if match.group("owner") not in _TRUSTED:
        return "it is owned by an account other than SYSTEM or Administrators"
    aces = re.findall(r"\(([^()]*)\)", match.group("aces"))
    if not aces:
        return "it has no access list"
    seen = set()
    for ace in aces:
        parts = ace.split(";")
        if len(parts) != 6 or parts[0] != "A":
            return "its access list has an entry that is not a plain allow"
        if parts[5] not in _TRUSTED:
            return "another account has access to it"
        seen.add(_TRUSTED[parts[5]])
    if SYSTEM_SID not in seen:
        return "SYSTEM has no access to it"
    return ""


# ---------------------------------------------------------------------------
# Asked of Windows (never run on the Linux CI)
# ---------------------------------------------------------------------------


def _known_folder(guid_fields: tuple) -> Path | None:
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    d1, d2, d3, d4 = guid_fields
    guid = GUID(d1, d2, d3, (ctypes.c_ubyte * 8)(*d4))
    shell32 = ctypes.WinDLL("shell32")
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
    out = ctypes.c_void_p()
    if get(ctypes.byref(guid), 0, None, ctypes.byref(out)) != 0 or not out.value:
        return None
    try:
        return Path(ctypes.wstring_at(out.value))
    finally:
        ole32.CoTaskMemFree(out)


def program_data() -> Path | None:
    """The machine's ProgramData folder, as Windows names it
    (FOLDERID_ProgramData), not as an environment variable does."""
    return _known_folder(
        (0x62AB5D82, 0xFDC1, 0x4DC3, (0xA9, 0xDD, 0x07, 0x0D, 0x1D, 0x49, 0x5D, 0x97))
    )


def system_dir() -> Path:
    """C:\\Windows\\System32, asked of Windows."""
    import ctypes

    buf = ctypes.create_unicode_buffer(260)
    size = ctypes.WinDLL("kernel32").GetSystemDirectoryW(buf, 260)
    if not size or size >= 260:
        raise OSError("the Windows system folder could not be found")
    return Path(buf.value)


def is_reparse_point(path: Path) -> bool:
    """A junction or a link, which would lead somewhere else; True too when
    the folder cannot be asked about."""
    import ctypes
    from ctypes import wintypes

    get = ctypes.WinDLL("kernel32").GetFileAttributesW
    get.argtypes = [wintypes.LPCWSTR]
    get.restype = wintypes.DWORD
    attributes = get(str(path))
    if attributes == 0xFFFFFFFF:
        return True
    return bool(attributes & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT


def sddl_of(path: Path) -> str:
    """The owner and access list of ``path`` in Windows' text form, "" when
    they cannot be read."""
    import ctypes
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32")
    kernel32 = ctypes.WinDLL("kernel32")
    info = 0x1 | 0x4  # OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION
    get = advapi32.GetNamedSecurityInfoW
    get.argtypes = [
        wintypes.LPCWSTR,
        ctypes.c_int,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    get.restype = wintypes.DWORD
    to_text = advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW
    to_text.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.ULONG),
    ]
    to_text.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    descriptor = ctypes.c_void_p()
    # 1: SE_FILE_OBJECT
    if get(str(path), 1, info, None, None, None, None, ctypes.byref(descriptor)) != 0:
        return ""
    text = ctypes.c_void_p()
    try:
        if not to_text(descriptor, 1, info, ctypes.byref(text), None):
            return ""
        try:
            return ctypes.wstring_at(text.value)
        finally:
            kernel32.LocalFree(text)
    finally:
        kernel32.LocalFree(descriptor)


def _create_private(path: Path) -> None:
    """CreateDirectory with PRIVATE_SDDL, so the folder is never there with
    any other access list, not even for a moment. A folder already there is
    left as it is (the caller checks it)."""
    import ctypes
    from ctypes import wintypes

    class SECURITY_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("nLength", wintypes.DWORD),
            ("lpSecurityDescriptor", ctypes.c_void_p),
            ("bInheritHandle", wintypes.BOOL),
        ]

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    from_text = advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW
    from_text.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.ULONG),
    ]
    from_text.restype = wintypes.BOOL
    create = kernel32.CreateDirectoryW
    create.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(SECURITY_ATTRIBUTES)]
    create.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    descriptor = ctypes.c_void_p()
    if not from_text(PRIVATE_SDDL, 1, ctypes.byref(descriptor), None):
        raise OSError("the folder's access list could not be built")
    try:
        attributes = SECURITY_ATTRIBUTES(
            ctypes.sizeof(SECURITY_ATTRIBUTES), descriptor.value, False
        )
        if not create(str(path), ctypes.byref(attributes)):
            error = ctypes.get_last_error()
            if error != 183:  # ERROR_ALREADY_EXISTS
                raise OSError(f"the folder could not be made (Windows error {error})")
    finally:
        kernel32.LocalFree(descriptor)


def folder_problem(path: Path) -> str:
    """Empty when ``path`` is a real folder left to SYSTEM and
    Administrators alone."""
    if is_reparse_point(path):
        return "it is missing, or it is a link to another folder"
    if not os.path.isdir(path):
        return "it is not a folder"
    return sddl_problem(sddl_of(path))


def make_private_dir(path: Path) -> None:
    """Make ``path`` for SYSTEM and Administrators alone, or, when it is
    already there, insist that it is. Raises OSError with the reason."""
    _create_private(path)
    problem = folder_problem(path)
    if problem:
        raise OSError(f"{path}: {problem}")


def running_as_system() -> bool:
    """Whether this process runs as the SYSTEM account (the startup task's)."""
    import ctypes
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32")
    kernel32 = ctypes.WinDLL("kernel32")

    class SID_AND_ATTRIBUTES(ctypes.Structure):
        _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]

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
    advapi32.ConvertSidToStringSidW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(
        kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token)  # TOKEN_QUERY
    ):
        return False
    try:
        buf = ctypes.create_string_buffer(256)
        needed = wintypes.DWORD()
        # 1: TokenUser
        if not advapi32.GetTokenInformation(token, 1, buf, 256, ctypes.byref(needed)):
            return False
        user = ctypes.cast(buf, ctypes.POINTER(SID_AND_ATTRIBUTES)).contents
        text = ctypes.c_void_p()
        if not advapi32.ConvertSidToStringSidW(user.Sid, ctypes.byref(text)):
            return False
        try:
            return ctypes.wstring_at(text.value) == SYSTEM_SID
        finally:
            kernel32.LocalFree(text)
    finally:
        kernel32.CloseHandle(token)


def _same_folder(a, b) -> bool:
    def norm(p):
        return os.path.normcase(os.path.normpath(str(p))).rstrip("\\/")

    return bool(a) and bool(b) and norm(a) == norm(b)


def install_mode(exe_dir: Path, registry=None) -> str:
    """How the copy in ``exe_dir`` was installed: "all-users" when the
    installer registered that folder for the whole computer, "per-user"
    when it registered it for this person, "" when neither did (a portable
    copy, or another copy than the registered one). ``registry`` is the
    winreg module (tests hand in a stand-in)."""
    if registry is None:
        import winreg as registry

    def app_path(root, view) -> str:
        try:
            with registry.OpenKey(
                root, UNINSTALL_KEY, 0, registry.KEY_READ | view
            ) as key:
                value, kind = registry.QueryValueEx(key, APP_PATH_VALUE)
        except OSError:
            return ""
        return value if kind == registry.REG_SZ and isinstance(value, str) else ""

    for view in (registry.KEY_WOW64_64KEY, registry.KEY_WOW64_32KEY):
        if _same_folder(app_path(registry.HKEY_LOCAL_MACHINE, view), exe_dir):
            return "all-users"
    if _same_folder(app_path(registry.HKEY_CURRENT_USER, 0), exe_dir):
        return "per-user"
    return ""


def _schtasks(arguments: list[str], timeout: int = 60) -> int:
    """Run Windows' own schtasks.exe with a fixed argument list; its exit
    code, or -1 when it could not be run."""
    try:
        done = subprocess.run(  # noqa: S603 - full path, fixed arguments, no shell
            [str(system_dir() / "schtasks.exe"), *arguments],
            capture_output=True,
            timeout=timeout,
            check=False,
            creationflags=0x08000000,  # CREATE_NO_WINDOW
        )
    except (OSError, subprocess.SubprocessError):
        return -1
    return done.returncode


def task_exists(name: str) -> bool:
    return _schtasks(["/Query", "/TN", name]) == 0


# ---------------------------------------------------------------------------
# The one-shot task that applies a server's update
# ---------------------------------------------------------------------------

# Everything after the program in the task's command line, but for the
# script's own path: no profile is loaded, nothing is asked, and the script
# runs though it is not signed (the folder it is in is the protection).
POWERSHELL_ARGUMENTS = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File"


def task_xml(powershell: Path, script: Path) -> str:
    """The task: run as SYSTEM, started on demand, and again when Windows
    starts (so an update cut off by a power failure is picked up; the script
    deletes the task when it is done). One action: Windows PowerShell, by
    its full path, running ``script`` with no arguments. Both paths are
    places Windows itself named (its system folder, and the update folder
    under ProgramData); nothing from the network or from a company is in
    the command line."""
    for path in (powershell, script):
        if '"' in str(path) or "\n" in str(path):
            raise OSError("a path that cannot be put in a task")
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>SlowBooks Pro: installs the update this server downloaded and verified, then removes itself.</Description>
  </RegistrationInfo>
  <Triggers>
    <BootTrigger>
      <Enabled>true</Enabled>
    </BootTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{SYSTEM_SID}</UserId>
      <RunLevel>HighestAvailable</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>false</StartWhenAvailable>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <ExecutionTimeLimit>PT3H</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{_xml(str(powershell))}</Command>
      <Arguments>{_xml(f'{POWERSHELL_ARGUMENTS} "{script}"')}</Arguments>
    </Exec>
  </Actions>
</Task>
"""


def powershell_exe() -> Path:
    return system_dir() / "WindowsPowerShell" / "v1.0" / "powershell.exe"


def delete_update_task() -> None:
    _schtasks(["/Delete", "/TN", UPDATE_TASK, "/F"])


def register_update_task(script: Path, stage: Path) -> None:
    """Register the one-shot task from a definition written in the staging
    folder. A task of that name left from before is removed first, so the
    new one never inherits anything from it. Raises OSError when Windows
    refuses."""
    definition = stage / "task.xml"
    definition.write_text(task_xml(powershell_exe(), script), encoding="utf-16")
    delete_update_task()
    code = _schtasks(["/Create", "/TN", UPDATE_TASK, "/XML", str(definition), "/F"])
    if code != 0:
        raise OSError(f"Windows did not register the update task (schtasks {code})")


def run_update_task() -> None:
    code = _schtasks(["/Run", "/TN", UPDATE_TASK])
    if code != 0:
        raise OSError(f"Windows did not start the update task (schtasks {code})")


# ---------------------------------------------------------------------------
# The staged installer, held so it cannot be replaced
# ---------------------------------------------------------------------------


class _Held:
    def __init__(self, handle):
        self._handle = handle

    def close(self) -> None:
        if self._handle is not None:
            import ctypes

            ctypes.windll.kernel32.CloseHandle(self._handle)
            self._handle = None


def hold_open(path: Path) -> _Held:
    """Open ``path`` for reading and let others only read it: until close()
    nothing can write to it, rename it, replace it or delete it. The checks
    and the installer's own start both only read, so they go through.
    Raises OSError when the file cannot be held (a link is refused)."""
    import ctypes
    from ctypes import wintypes

    GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING = 0x80000000, 0x1, 3
    FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
    if is_reparse_point(path):
        raise OSError("the staged installer is a link")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    handle = kernel32.CreateFileW(
        str(path),
        GENERIC_READ,
        FILE_SHARE_READ,
        None,
        OPEN_EXISTING,
        FILE_FLAG_OPEN_REPARSE_POINT,
        None,
    )
    if handle is None or handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return _Held(handle)
