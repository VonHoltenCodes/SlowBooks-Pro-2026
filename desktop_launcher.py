"""SlowBooks Pro — native desktop launcher.

Entry point for the no-Docker desktop install (Windows and macOS, but runs
anywhere Python does). What it does, in order:

  1. Prepares .env (copies .env.example on first run, generates a real
     PAYROLL_ENCRYPTION_SECRET, sets APP_DEBUG=true / FORCE_HTTPS=false /
     APP_HOST=127.0.0.1 — correct for a loopback-only desktop install;
     --serve-lan writes SLOWBOOKS_SERVER_EDITION=1 and APP_DEBUG=false).
  2. Shows a company picker (like QuickBooks' "File → Open Company"):
     each company is its own SQLite file under
     the platform's per-user application-data directory, tracked in
     companies.json. Pick one or create a new one.
  3. Points DATABASE_URL at the chosen company's .db file, runs
     `alembic upgrade head` (idempotent), starts uvicorn on 127.0.0.1,
     and opens the app in a native window (pywebview → WebView2).
  4. When the window closes, the server is shut down.

To switch companies: close the window and relaunch — the picker appears
again. One window at a time per data folder: a second copy says SlowBooks
Pro is already running and exits. Flags:
  --no-window   start the server and print the URL (no native window)
  --serve-lan   Server Edition mode: serve the LAN, no window (binds
                0.0.0.0, or --bind IP for one interface). Plain HTTP —
                trusted networks only for now.
  --setup-only  prepare .env and data directories, then exit
  --smoke-test  CI self-test: create a company, boot the server, render a
                PDF, exit 0/1
  --hidden      windowless mode -- redirects output to launcher.log and
                shows a popup instead of a console on fatal startup
                errors. Automatic in the installed (frozen) build.
  --port N      override the port (default: APP_PORT from .env, else 3001)

The installed Windows build is this same file frozen by PyInstaller: the
read-only app files live in the install dir, everything writable lives
under %LOCALAPPDATA%\\SlowBooksPro, and the server child is this exe
re-executed with the internal --_serve flag (no separate Python needed).
"""

import argparse
import hashlib
import http.client
import json
import math
import ntpath
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime
from html import escape as _html_escape
from pathlib import Path
from string import Template

# The product's name with its edition year (app/__init__.py). A bundle too
# broken to import it must still be able to say so in a dialog.
try:
    from app import PRODUCT_NAME
except Exception:  # pragma: no cover - a damaged install
    PRODUCT_NAME = "SlowBooks Pro"

# PyInstaller: the read-only application files (app/, migrations/,
# alembic.ini, .env.example) live in the bundle; everything writable
# (.env, companies, uploads, backups, logs) lives in the per-user data
# area. From source, both are the repo checkout — unchanged behavior.
FROZEN = bool(getattr(sys, "frozen", False))
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def get_data_dir() -> Path:
    """Same resolution as app.services.company_service.data_dir(), duplicated
    here so --setup-only works before the app's dependencies are installed."""
    override = os.environ.get("SLOWBOOKS_DATA_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "SlowBooksPro" / "data"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "SlowBooksPro" / "data"
    return Path.home() / ".slowbookspro" / "data"


def _config_dir() -> Path:
    """Writable per-user config root (parent of the data dir when frozen)."""
    return get_data_dir().parent if FROZEN else Path(__file__).resolve().parent


def _purge_stale_webview_cache(storage_dir: Path, current_version: str) -> None:
    """Drop WebView2's HTTP disk cache on the first launch of a new version.

    The persistent profile (private_mode=False fix from v2.1.1) also
    persists the renderer's disk cache across app updates — field report:
    a 2.4.1 update kept rendering the previous version's cached
    index.html/JS. Cookies are deliberately left alone so logins survive;
    only the cache directories go.
    """
    import shutil

    marker = storage_dir / "app-version.txt"
    try:
        if (
            marker.exists()
            and marker.read_text(encoding="utf-8").strip() == current_version
        ):
            return
    except OSError:
        pass
    for pattern in ("**/Cache", "**/Code Cache", "**/GPUCache"):
        for path in storage_dir.glob(pattern):
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
    try:
        marker.write_text(current_version, encoding="utf-8")
    except OSError:
        pass  # purge again next launch; never block startup on this


ENV_EXAMPLE = ROOT / ".env.example"


def env_file() -> Path:
    """Writable per-user .env. Resolved on every call (not at import) so
    --data-dir / SLOWBOOKS_DATA_DIR, which are applied after this module
    loads, move the .env along with the rest of the data directory."""
    return _config_dir() / ".env"


def _bootstrap_frozen_runtime() -> None:
    """Make the bundled Pango/GObject DLLs and the system fonts visible to
    WeasyPrint — must run before anything imports weasyprint (both in this
    process and, because it's module-level, in the --_serve child)."""
    gtk_dir = ROOT / "gtk"
    if gtk_dir.is_dir():
        os.environ.setdefault("WEASYPRINT_DLL_DIRECTORIES", str(gtk_dir))
        try:
            os.add_dll_directory(str(gtk_dir))
        except OSError:
            pass

    # MSYS2-built Pango finds fonts through fontconfig, not Windows GDI —
    # point it at C:\Windows\Fonts via a generated fonts.conf.
    try:
        conf_dir = _config_dir()
        conf_dir.mkdir(parents=True, exist_ok=True)
        win_fonts = os.path.join(
            os.environ.get("WINDIR", r"C:\Windows"), "Fonts"
        ).replace("\\", "/")
        cache_dir = str(conf_dir / "fc-cache").replace("\\", "/")
        conf_path = conf_dir / "fonts.conf"
        conf_path.write_text(
            '<?xml version="1.0"?>\n'
            '<!DOCTYPE fontconfig SYSTEM "fonts.dtd">\n'
            "<fontconfig>\n"
            f"  <dir>{win_fonts}</dir>\n"
            f"  <cachedir>{cache_dir}</cachedir>\n"
            "</fontconfig>\n",
            encoding="utf-8",
        )
        os.environ["FONTCONFIG_FILE"] = str(conf_path)
    except OSError:
        pass  # PDF rendering may still work; don't block app startup


def _bootstrap_frozen_macos_runtime() -> None:
    """Point WeasyPrint at the bundled dylibs and system font directories."""
    frameworks_dir = Path(sys.executable).parent.parent / "Frameworks"
    fallback = os.environ.get("DYLD_FALLBACK_LIBRARY_PATH", "")
    fallback_parts = [str(frameworks_dir)]
    if fallback:
        fallback_parts.append(fallback)
    os.environ["DYLD_FALLBACK_LIBRARY_PATH"] = os.pathsep.join(fallback_parts)

    # Homebrew's fontconfig file points back into /opt/homebrew. A signed app
    # must remain self-contained, so give the bundled library a tiny per-user
    # configuration that uses macOS fonts and a writable cache.
    try:
        from xml.sax.saxutils import escape

        config_dir = _config_dir()
        cache_dir = config_dir / "fontconfig-cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        fonts_conf = config_dir / "fonts.conf"
        font_dirs = [
            Path("/System/Library/Fonts"),
            Path("/Library/Fonts"),
            Path.home() / "Library" / "Fonts",
        ]
        dirs_xml = "\n".join(f"  <dir>{escape(str(path))}</dir>" for path in font_dirs)
        contents = (
            '<?xml version="1.0"?>\n'
            '<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n'
            "<fontconfig>\n"
            f"{dirs_xml}\n"
            f"  <cachedir>{escape(str(cache_dir))}</cachedir>\n"
            "</fontconfig>\n"
        )
        if (
            not fonts_conf.exists()
            or fonts_conf.read_text(encoding="utf-8") != contents
        ):
            fonts_conf.write_text(contents, encoding="utf-8")
        os.environ["FONTCONFIG_FILE"] = str(fonts_conf)
    except OSError:
        pass


# A portable copy extracted from a downloaded .zip (Windows). Explorer's
# Extract All copies the download's internet mark (the Zone.Identifier
# stream) onto every file it extracts, and .NET Framework, which pywebview's
# window runs on through pythonnet, will not load a marked DLL: the window
# never opened, and the message blamed WebView2. Unblocking the .zip before
# extracting avoids it; these do the same for the program's own .NET DLLs
# only, after the person has chosen to start the signed program.
_ZONE_STREAM = ":Zone.Identifier"


def _has_zone_mark(path: str) -> bool:
    """Does Windows mark this file as downloaded? (Its Zone.Identifier
    stream; on any other system the open fails and the answer is no.)"""
    try:
        with open(path + _ZONE_STREAM, "rb"):
            return True
    except OSError:
        return False


def _remove_zone_mark(path: str) -> None:
    """What Properties > Unblock does to one file."""
    os.remove(path + _ZONE_STREAM)


# The only DLLs whose mark matters: the .NET assemblies that pythonnet and
# pywebview load through .NET Framework (shown on Windows 11, Nov 2026).
# The native DLLs, the .pyd files and clr_loader's DLL load with the mark,
# so they keep it. Each is a folder under _internal, and only the DLLs
# directly in it (not webview/lib/runtimes/, the native loaders).
_MANAGED_DLL_FOLDERS = (("pythonnet", "runtime"), ("webview", "lib"))
_MANAGED_DLL_FOLDER_NAMES = " and ".join(
    "\\".join(parts) for parts in _MANAGED_DLL_FOLDERS
)


def _is_bundle_folder(root: Path) -> bool:
    """Is ``root`` the "_internal" folder directly beside the running exe,
    the layout this copy was built with? Anything else (a future build that
    puts its files beside the exe, a source run) is never touched."""
    exe_dir = Path(sys.executable).parent
    return root.name.lower() == "_internal" and os.path.normcase(
        os.path.abspath(root.parent)
    ) == os.path.normcase(os.path.abspath(exe_dir))


def _marked_program_dlls(root: Path) -> list[Path]:
    """The .NET DLLs in the named folders of the program's own folder that
    carry the internet mark. Each path is resolved and must stay inside the
    resolved program folder, so a junction or symbolic link that leads out
    of it is never followed."""
    try:
        base = root.resolve(strict=True)
    except OSError:
        return []
    found = []
    for parts in _MANAGED_DLL_FOLDERS:
        try:
            entries = list(root.joinpath(*parts).iterdir())
        except OSError:
            continue
        for entry in entries:
            if entry.suffix.lower() != ".dll":
                continue
            try:
                real = entry.resolve(strict=True)
            except OSError:
                continue
            if not real.is_relative_to(base) or not real.is_file():
                continue
            if _has_zone_mark(str(real)):
                found.append(real)
    return sorted(found)


def _is_installed_copy() -> bool:
    """The installer leaves its uninstaller beside the exe; a portable copy
    has none."""
    return (Path(sys.executable).parent / "unins000.exe").exists()


def unblock_portable_copy(root: Path | None = None) -> list[Path]:
    """Remove the internet mark from the portable copy's own .NET DLLs (the
    named folders in ``root`` only), so the window can open. Nothing happens
    on the installed copy, outside Windows, from source, when ``root`` is
    not the "_internal" folder beside the exe, or when no DLL is marked.
    Returns the DLLs still marked (the folder may be read-only), for the
    message."""
    if not (FROZEN and sys.platform == "win32") or _is_installed_copy():
        return []
    root = ROOT if root is None else root
    if not _is_bundle_folder(root):
        return []
    started = time.perf_counter()
    marked = _marked_program_dlls(root)
    left = []
    for path in marked:
        try:
            _remove_zone_mark(str(path))
        except OSError:
            left.append(path)
    took = round((time.perf_counter() - started) * 1000)
    if len(left) < len(marked):
        print(
            f"This copy was extracted from a downloaded .zip, so Windows had "
            f"marked its files as downloaded; the mark was removed from "
            f"{len(marked) - len(left)} .NET DLLs in {_MANAGED_DLL_FOLDER_NAMES} "
            f"under {root}, as Unblock does, so the window can open "
            f"({took} ms). No other file was changed."
        )
    if left:
        print(
            f"The mark could not be removed from {len(left)} of its .NET "
            f"DLLs, for example {left[0]}."
        )
    return left


def _still_marked() -> bool:
    """Are any of this copy's .NET DLLs still marked as downloaded? (For the
    message when the window fails; an error here is a no.)"""
    try:
        return bool(_marked_program_dlls(ROOT))
    except Exception:
        return False


def _blocked_download_message() -> str:
    """The window could not open because this copy's DLLs are still marked
    as downloaded, so Windows will not load them."""
    return (
        "Windows has marked this copy's own files as downloaded from "
        "the internet, and will not load them. That happens when a downloaded "
        ".zip is extracted without being unblocked first. SlowBooks Pro could "
        "not remove the mark itself (the folder may be read-only). WebView2 "
        "is probably not the problem.\n"
        "\n"
        "To fix it:\n"
        "  1. Close this message.\n"
        "  2. Right-click the downloaded .zip and choose Properties.\n"
        "  3. At the bottom of the General tab, tick Unblock, then press OK.\n"
        "  4. Extract the .zip again, into a new folder, and start "
        "SlowBooksPro.exe from there.\n"
        f"Or install SlowBooks Pro with its installer, {WINDOWS_INSTALLER}."
    )


if FROZEN:
    if sys.platform == "win32":
        _bootstrap_frozen_runtime()
    elif sys.platform == "darwin":
        _bootstrap_frozen_macos_runtime()

# Must match app/config.py's shipped placeholder — a real secret is
# generated to replace it (or an empty value) on first run.
_PLACEHOLDER_PAYROLL_KEY = "slowbooks-dev-payroll-key-change-me"


# ---------------------------------------------------------------------------
# .env handling
# ---------------------------------------------------------------------------


def _read_env_lines() -> list[str]:
    if not env_file().exists():
        return []
    return env_file().read_text(encoding="utf-8").splitlines()


def get_env_value(key: str) -> str | None:
    for line in _read_env_lines():
        stripped = line.strip()
        if stripped.startswith(f"{key}="):
            return stripped[len(key) + 1 :].strip().strip('"').strip("'")
    return None


def set_env_value(key: str, value: str) -> None:
    """Set key=value in .env, replacing an existing assignment in place."""
    lines = _read_env_lines()
    replaced = False
    for i, line in enumerate(lines):
        if line.strip().startswith(f"{key}="):
            lines[i] = f"{key}={value}"
            replaced = True
            break
    if not replaced:
        lines.append(f"{key}={value}")
    env_file().write_text("\n".join(lines) + "\n", encoding="utf-8")


def _name_env_file() -> str:
    """Name the .env app modules load (SLOWBOOKS_ENV_FILE) unless one is
    named already (#812): a rig or a shell that points the app at its own
    .env keeps it. An empty value names nothing."""
    if not os.environ.get("SLOWBOOKS_ENV_FILE"):
        os.environ["SLOWBOOKS_ENV_FILE"] = str(env_file())
    return os.environ["SLOWBOOKS_ENV_FILE"]


def prepare_env(server_edition: bool = False) -> None:
    """Idempotent first-run .env preparation.

    ``server_edition`` is a --serve-lan run that serves beyond loopback: its
    .env gets SLOWBOOKS_SERVER_EDITION=1 with APP_DEBUG=false (#812) instead
    of the window's APP_DEBUG=true."""
    env_file().parent.mkdir(parents=True, exist_ok=True)
    if not env_file().exists():
        if ENV_EXAMPLE.exists():
            env_file().write_text(
                ENV_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8"
            )
        else:
            env_file().write_text("", encoding="utf-8")
        if os.name != "nt":
            env_file().chmod(0o600)
        print(f"Created {env_file()}")
    elif os.name != "nt":
        try:
            env_file().chmod(0o600)
        except OSError:
            print(f"WARNING: could not restrict permissions on {env_file()}")

    # Any app modules imported after this point must read the writable desktop
    # environment, never a bundled .env -- unless an env file is named
    # already, which is kept (#812).
    _name_env_file()

    if server_edition:
        # Server Edition (#812): plain HTTP to the office network is the one
        # production check it needs waived, and SLOWBOOKS_SERVER_EDITION=1
        # waives that alone; debug stays off. A host set up before 2.32.0
        # has APP_DEBUG=true here, which this replaces.
        set_env_value("SLOWBOOKS_SERVER_EDITION", "1")
        set_env_value("APP_DEBUG", "false")
    else:
        # APP_DEBUG=true is correct here because this deployment only ever
        # talks to 127.0.0.1: it disables the HTTPS/TLS production gates
        # (which don't apply to loopback traffic) and nothing else
        # security-critical. A quick trial's --serve-lan shares this .env
        # with the window, so its switch is put back to 0.
        set_env_value("APP_DEBUG", "true")
        if get_env_value("SLOWBOOKS_SERVER_EDITION") is not None:
            set_env_value("SLOWBOOKS_SERVER_EDITION", "0")
    set_env_value("FORCE_HTTPS", "false")
    # Loopback only — the desktop app is single-user, never a LAN server.
    set_env_value("APP_HOST", "127.0.0.1")

    # A real encryption secret is required regardless of database choice:
    # never leave payroll PII protected by the placeholder that ships in
    # the source tree.
    current = get_env_value("PAYROLL_ENCRYPTION_SECRET")
    if not current or current == _PLACEHOLDER_PAYROLL_KEY:
        set_env_value("PAYROLL_ENCRYPTION_SECRET", secrets.token_urlsafe(32))
        print("Generated PAYROLL_ENCRYPTION_SECRET")

    # Session-cookie signing key. Persisting it here (instead of letting
    # the app fall back to its .slowbooks-session.key file next to the
    # code) keeps the install dir read-only and sessions valid across
    # restarts.
    if not get_env_value("SESSION_SECRET_KEY"):
        set_env_value("SESSION_SECRET_KEY", secrets.token_urlsafe(48))
        print("Generated SESSION_SECRET_KEY")

    # Field-level settings encryption historically fell back to a key file
    # next to the source tree. In a frozen app that location is inside the
    # signed, read-only bundle, so persist the key in the per-user .env too.
    if not get_env_value("SETTINGS_ENCRYPTION_KEY"):
        from cryptography.fernet import Fernet

        set_env_value("SETTINGS_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
        print("Generated SETTINGS_ENCRYPTION_KEY")

    if os.name != "nt":
        try:
            env_file().chmod(0o600)
        except OSError:
            print(f"WARNING: could not restrict permissions on {env_file()}")

    data_dir = get_data_dir()
    (data_dir / "companies").mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Server lifecycle
# ---------------------------------------------------------------------------


# What the window's picker hands its server child (#719): this run's window
# secret, and whether the company was opened with its recovery key. Set by
# PickerApi alone, so a headless run (--serve-lan, --no-window) never has it.
_WINDOW_ENV: dict = {}

# The window on a firm's install (#1961, app/services/firm_window.py): the
# window's loopback server is started on the firm's home file and serves
# every company on the list, the way a served install does. "on" while such
# a server is the window's; "keys" are the companies encrypted under a key
# of their own that someone unlocked at this window during this run
# ({file: key}), held here only and handed to the server child in its
# environment. Never Server Edition, never a windowless run.
_FIRM_WINDOW: dict = {"on": False, "keys": {}}
# When this run of the app began, by this computer's clock. On a firm's
# install the window's server signs out a sign-in from any other run.
_RUN_BEGAN = int(time.time())

# The backup at close (#1538): every server child this launcher starts is
# given this run's close secret, and stop_server sends it back to ask the
# child for the backup (when its administrator turned it on) before
# stopping it. Only the launcher and its own children ever hold it.
_CLOSE_SECRET = secrets.token_urlsafe(32)
# How long a close waits for that backup. A 1 GB company file is copied
# in about 3 seconds on an NVMe drive, 12 when encrypted (docs/backups.md);
# past this the company is closed anyway, and the next open says the backup
# was not finished.
CLOSE_BACKUP_WAIT = 120.0
# How long a server that stopped answering (it got the Ctrl+C too, and is
# making the backup in its own shutdown) is given before it is stopped.
CLOSE_SHUTDOWN_WAIT = 60.0


def _server_env(
    db_url: str, port: int, bind_host: str = "127.0.0.1", key: bytes | None = None
) -> dict:
    env = dict(os.environ)
    # The company file's key (#290), when the file is encrypted: the server
    # child and a migration child take it from here, so neither opens the
    # file without it. A value inherited from the shell never leaks through.
    env.pop("SLOWBOOKS_COMPANY_FILE_KEY", None)
    if key is not None:
        env["SLOWBOOKS_COMPANY_FILE_KEY"] = key.hex()
    # The window's own secret (#719, app/services/desktop_window.py): only a
    # loopback server the window's picker starts gets it, never Server
    # Edition or a windowless run, and never a value from the shell.
    from app.services import desktop_window

    env.pop(desktop_window.SECRET_ENV, None)
    env.pop(desktop_window.RECOVERY_OPENED_ENV, None)
    # #1538: the close secret, for every child; never a value from the shell
    from app.services import close_backup

    env[close_backup.CLOSE_SECRET_ENV] = _CLOSE_SECRET
    if bind_host == "127.0.0.1" and _WINDOW_ENV.get("secret"):
        env[desktop_window.SECRET_ENV] = _WINDOW_ENV["secret"]
        if _WINDOW_ENV.get("recovery"):
            env[desktop_window.RECOVERY_OPENED_ENV] = "1"
    # Beyond loopback is Server Edition (#812): its switch waives the HTTPS
    # start-up check alone and debug stays off. The window's loopback
    # server keeps APP_DEBUG=true.
    lan = bind_host != "127.0.0.1"
    from app.services import firm_window

    env.pop(firm_window.ENV, None)
    env.pop(firm_window.KEYS_ENV, None)
    env.pop(firm_window.SINCE_ENV, None)
    if not lan and _FIRM_WINDOW.get("on") and _WINDOW_ENV.get("secret"):
        env[firm_window.ENV] = "1"
        # when this run of the app began, which tells it from every other
        # run: a sign-in from another is asked for again
        # (firm_window.left_before_this_run)
        env[firm_window.SINCE_ENV] = str(_RUN_BEGAN)
        keys = _FIRM_WINDOW.get("keys") or {}
        if keys:
            env[firm_window.KEYS_ENV] = json.dumps(
                {name: key.hex() for name, key in keys.items()}
            )
    env.update(
        {
            "DATABASE_URL": db_url,
            "APP_DEBUG": "false" if lan else "true",
            "SLOWBOOKS_SERVER_EDITION": "1" if lan else "0",
            "FORCE_HTTPS": "false",
            "APP_HOST": bind_host,
            # Server Edition groundwork: anything beyond loopback flips the
            # flag the frontend uses to show the SERVER EDITION header.
            "SLOWBOOKS_SERVER_MODE": "0" if bind_host == "127.0.0.1" else "1",
            "APP_PORT": str(port),
            "SLOWBOOKS_DATA_DIR": str(get_data_dir()),
            # Where app/config.py loads .env from (the install dir is
            # read-only when frozen), and the flag the frontend uses to
            # enable desktop-only behavior like the update check.
            # An env file already named is kept (#812).
            "SLOWBOOKS_ENV_FILE": os.environ.get("SLOWBOOKS_ENV_FILE")
            or str(env_file()),
            "SLOWBOOKS_DESKTOP": "1",
        }
    )
    return env


def open_log_for_append(path):
    """launcher.log, open so that every write goes to the end of the file,
    whoever makes it.

    The server is a child process that writes through this handle, and a
    second copy of the app writes its one line through a handle of its own.
    On Windows `open(path, "a")` appends only in the process that opened it:
    the C runtime seeks to the end before each of its own writes, and a child
    that inherits the handle writes wherever the handle's position was left.
    So the server's next request line was written over what the second copy
    had just added (the 2.33.3 gate, skytech W1-1). A handle opened with
    append access alone is appended to by Windows itself, in every process
    that holds it. Elsewhere O_APPEND already means that."""
    if os.name != "nt":
        return open(path, "a", encoding="utf-8", buffering=1)
    try:
        import ctypes
        import msvcrt
        from ctypes import wintypes

        create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
        create.restype = wintypes.HANDLE
        create.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        # FILE_APPEND_DATA | FILE_READ_ATTRIBUTES | SYNCHRONIZE, and no
        # FILE_WRITE_DATA: without it a write cannot land anywhere but the end
        access = 0x0004 | 0x0080 | 0x00100000
        share = 0x1 | 0x2 | 0x4  # read, write, delete: as open() shares it
        handle = create(str(path), access, share, None, 4, 0x80, None)  # OPEN_ALWAYS
        if handle in (None, wintypes.HANDLE(-1).value):
            raise OSError(ctypes.get_last_error(), "CreateFileW")
        try:
            # binary, as open() makes its own: the text layer above writes the
            # line ends, and a text-mode descriptor would write them twice
            fd = msvcrt.open_osfhandle(handle, os.O_APPEND | os.O_BINARY)
        except OSError:
            ctypes.WinDLL("kernel32").CloseHandle(wintypes.HANDLE(handle))
            raise
        return os.fdopen(fd, "a", encoding="utf-8", buffering=1)
    except Exception:
        # the log is a convenience: any surprise here falls back to the
        # plain open, which is what every release before this one did
        return open(path, "a", encoding="utf-8", buffering=1)


def migrate(db_url: str, output=None, key: bytes | None = None) -> None:
    """Run `alembic upgrade head` against the chosen company database.

    ``key`` is the company file's key when it is encrypted (#290): in hand
    before the migration opens the file, handed over in-process through
    the alembic config or to a child through its environment.

    Only meaningfully does work the first time a company file is opened
    (or after an app update ships new migrations); safe to run every time.

    `output`, when given an open file object, redirects alembic's own
    stdout/stderr there (used in --hidden mode, where there's no console
    to inherit and print to -- see launcher.log). None (the default)
    inherits the parent's console, unchanged from before.
    """
    if FROZEN and sys.platform == "win32":
        # A server updating itself overnight (#1991): the file is named
        # before it is changed, so a new version that then fails to start
        # is not replaced by the old program, which could not open it.
        from app.services import auto_update_server

        auto_update_server.note_migration_here(db_url, key)
    if FROZEN:
        # No child interpreter to run `-m alembic` in — run it in-process.
        # migrations/env.py gives config.attributes["database_url"]
        # precedence, so the process-wide DATABASE_URL doesn't matter.
        from alembic import command
        from alembic.config import Config

        cfg = Config(str(ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "migrations"))
        cfg.attributes["database_url"] = db_url
        cfg.attributes["company_file_key"] = key
        os.environ["SLOWBOOKS_DATA_DIR"] = str(get_data_dir())
        # env.py imports app.database (import-time engine): make sure that
        # binds to SQLite — the bundle ships no Postgres driver.
        os.environ["DATABASE_URL"] = db_url
        # one at a time in this process (two calls from the window at once
        # crossed over: the picker showed 'script', 2.35.0-rc.1 gate)
        from app.services import migration_lock

        with migration_lock.one_at_a_time():
            command.upgrade(cfg, "head")
        return

    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env=_server_env(db_url, 0, key=key),
        check=True,
        stdout=output,
        stderr=subprocess.STDOUT if output else None,
    )


# Each server child is given a random name and says it on /health
# (app/main.py), so the wait for it never takes another server on the same
# port for it (#1712). A name, not a secret: it lets nobody do anything.
SERVER_INSTANCE_ENV = "SLOWBOOKS_SERVER_INSTANCE"


def start_server(
    db_url: str,
    port: int,
    output=None,
    bind_host: str = "127.0.0.1",
    key: bytes | None = None,
) -> subprocess.Popen:
    if FROZEN:
        # Re-exec this same bundled exe; --_serve (handled at the top of
        # main()) turns the child into the uvicorn server. cwd must be
        # writable — the install dir is not.
        cmd = [sys.executable, "--_serve"]
        cwd = get_data_dir()
        cwd.mkdir(parents=True, exist_ok=True)
    else:
        # The same --_serve child as the frozen build, so a source run gets
        # the parent watcher too (#52). A bare `-m uvicorn` child had none:
        # Command-Q left it on the port, and the next launch was refused as
        # "already running". Host and port reach it through _server_env().
        cmd = [sys.executable, str(Path(__file__).resolve()), "--_serve"]
        cwd = ROOT
    env = _server_env(db_url, port, bind_host, key=key)
    env[SERVER_INSTANCE_ENV] = instance = secrets.token_hex(8)
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=output,
        stderr=subprocess.STDOUT if output else None,
    )
    # where stop_server asks it for the backup at close (#1538), and what
    # wait_for_health knows it by
    try:
        proc._slowbooks_port = port
        proc._slowbooks_instance = instance
    except AttributeError:
        pass  # a stand-in a test made
    return proc


# How long the launcher keeps waiting past its timeout after the server's
# start-up progress note last changed (#693).
STARTUP_STALL_SECONDS = 300
# How often the wait reads the progress note and asks /health, and how long
# one /health probe may take (W-109).
HEALTH_POLL_SECONDS = 0.5
HEALTH_PROBE_SECONDS = 0.5


def startup_progress_path() -> Path:
    """The note the server's one-time start-up jobs write (#693), next to
    launcher.log in the data folder."""
    from app.services import startup_progress

    return get_data_dir() / startup_progress.FILENAME


def _answered_by(resp, instance: str | None) -> bool:
    """Whether a /health answer is from the server given this name; any
    server's, when it was given none (a stand-in a test made)."""
    if instance is None:
        return True
    try:
        body = json.loads(resp.read())
    except (OSError, ValueError, http.client.HTTPException):
        return False
    return isinstance(body, dict) and body.get("instance") == instance


def wait_for_health(
    proc: subprocess.Popen,
    port: int,
    timeout: float = 120,
    host: str = "127.0.0.1",
    progress_path: Path | None = None,
    on_progress=None,
    stall: float = STARTUP_STALL_SECONDS,
) -> bool:
    """Wait for ``proc``'s own /health to answer 200. Another server that
    holds the port is not it, however it answers (#1712): ``proc`` then
    fails to take the port and exits, and this returns False.

    Past ``timeout`` it keeps waiting as long as the server is alive and its
    start-up progress note (``progress_path``) changed within the last
    ``stall`` seconds (#693): a big company file catching up its cash-basis
    lines takes longer than two minutes, and stopping the server halfway
    meant it never opened. ``on_progress(text)`` is called with the note's
    text each time it changes."""
    from app.services import startup_progress

    instance = getattr(proc, "_slowbooks_instance", None)
    url = f"http://{host}:{port}/health"
    deadline = time.monotonic() + timeout
    seen = None
    changed_at = None
    while True:
        started = time.monotonic()
        if proc.poll() is not None:
            return False  # server process died
        # The note first, every pass, and a short probe (W-109): on Windows a
        # refused loopback connect waits out the whole timeout, so with the
        # probe first at 2 s the note was read only every 2.5 s and a quick
        # step never reached the picker or launcher.log.
        if progress_path is not None:
            state = startup_progress.read(progress_path)
            if startup_progress.reason(state):
                return False  # the server refused the file and said why (#769)
            if state is not None and state != seen:
                seen = state
                changed_at = started
                text = startup_progress.describe(state)
                print(f"Starting up: {text}")
                if on_progress is not None and text:
                    try:
                        on_progress(text)
                    except Exception:
                        pass  # the status line is a courtesy
        try:
            with urllib.request.urlopen(url, timeout=HEALTH_PROBE_SECONDS) as resp:
                if resp.status == 200 and _answered_by(resp, instance):
                    return True
        except OSError:
            pass
        now = time.monotonic()
        if now >= deadline and (changed_at is None or now - changed_at >= stall):
            return False
        # about twice a second, the probe's own wait counted in
        time.sleep(max(0.0, HEALTH_POLL_SECONDS - (now - started)))


def close_backup_lines(results, seconds: float, who: str = "") -> list[str]:
    """launcher.log's line for each backup at close that was made or could
    not be, whichever process finished it: the launcher that asked for it,
    or the server by itself (``who`` then says so, #1735)."""
    lines = []
    for entry in results if isinstance(results, list) else []:
        if isinstance(entry, dict) and (entry.get("made") or entry.get("failed")):
            lines.append(
                "Backup at close: "
                + (
                    f"made {entry['made']}"
                    if entry.get("made")
                    else f"not made ({entry['failed']})"
                )
                + f" in {seconds:.1f} s"
                + (f" ({who})" if who else "")
            )
    return lines


def ask_for_close_backup(proc: subprocess.Popen | None) -> None:
    """Ask the company's server for the backup at close (#1538) and wait for
    it, up to CLOSE_BACKUP_WAIT. Never raises and never refuses the close:
    the server makes the backup only when its administrator turned it on,
    and keeps any failure for the notice the next open shows."""
    port = getattr(proc, "_slowbooks_port", None)
    if proc is None or not isinstance(port, int) or proc.poll() is not None:
        return
    from app.services import close_backup

    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/auth/company-closing",
        data=b"{}",
        method="POST",
        headers={
            "Content-Type": "application/json",
            close_backup.CLOSE_SECRET_HEADER: _CLOSE_SECRET,
        },
    )
    # straight to this computer's server, never through a proxy
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    started = time.monotonic()
    try:
        with opener.open(request, timeout=CLOSE_BACKUP_WAIT) as resp:
            out = json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        print(f"Backup at close: the server answered {exc.code}")
        return
    except (OSError, ValueError) as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, (ConnectionRefusedError, ConnectionResetError)):
            # It stopped answering: the same Ctrl+C reached it and it is
            # stopping on its own, making the backup in its shutdown.
            try:
                proc.wait(timeout=CLOSE_SHUTDOWN_WAIT)
            except subprocess.TimeoutExpired:
                pass
            # the server's own words for it are above this line (#1735)
            print(
                "Backup at close: the server was stopping already and makes "
                "it as it stops, "
                f"waited {time.monotonic() - started:.1f} s for it"
            )
        else:
            print(f"Backup at close: no answer ({exc!r}); closing anyway")
        return
    results = out.get("companies") if isinstance(out, dict) else None
    for line in close_backup_lines(results, time.monotonic() - started):
        print(line)


def stop_server(proc: subprocess.Popen | None) -> None:
    """Stop a company's server. One that came up and served its company is
    asked for the backup at close first (#1538)."""
    if proc is None or proc.poll() is not None:
        return
    if getattr(proc, "_slowbooks_served", None) is True:
        ask_for_close_backup(proc)
        if proc.poll() is not None:
            return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def _server_already_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/health", timeout=1
        ) as resp:
            return resp.status == 200
    except OSError:
        return False


def port_taken_message(platform: str = sys.platform) -> str:
    """The already-running sentence, naming where this system ends a process
    by hand: it said Task Manager on a Mac too (2.33.3 round 2, PM2-1)."""
    where = {"win32": "Task Manager", "darwin": "Activity Monitor"}.get(
        platform, "your system monitor"
    )
    return (
        "SlowBooks Pro is already running (another window is open). "
        f"Close it first -- or end the SlowBooksPro process in {where} "
        "if no window is visible -- then try again."
    )


PORT_TAKEN_MESSAGE = port_taken_message()


class LockedCompany(RuntimeError):
    """An encrypted company file whose key is in its keyring (#290): the
    picker unlocks it with an administrator's sign-in or the recovery key.
    ``str(exc)`` is the sentence to show."""


def launch_company(
    filename: str,
    port: int,
    output=None,
    bind_host: str = "127.0.0.1",
    persist: bool = True,
    key: bytes | None = None,
    on_progress=None,
) -> subprocess.Popen:
    """Point the app at a company file, migrate it, and start the server.

    ``on_progress(text)`` gets the server's start-up progress (#693) while
    the launcher waits for it, for the picker's status line.

    ``key`` is the company file's key when the picker unlocked it (#290:
    an administrator's sign-in or the recovery key); otherwise the key is
    resolved from the environment as before.

    ``persist`` records the choice as the desktop app's state (.env
    DATABASE_URL + last-opened) — right for the windowed picker, wrong for
    a headless --serve-lan / --no-window run, which would otherwise repoint
    the next windowed launch (issue #110). The server itself takes its
    DATABASE_URL from the environment start_server() builds, so nothing
    needs the file."""
    from app.services import company_file, company_service

    db_path = company_service.company_db_path(filename)
    if db_path is None:
        raise ValueError(f"Invalid company file name: {filename!r}")

    # The key is in hand before anything opens the file (#290): before the
    # already-running probe, before the migrations, before the server
    # child, which takes it from the environment start_server() builds. An
    # encrypted file with no key stops here, with one sentence.
    if key is None:
        key = company_file.resolve_key()
    company_file.sweep_stale_conversions(db_path)
    if company_file.is_encrypted_file(db_path):
        if key is None:
            from app.services import company_keyring

            if company_keyring.exists(db_path):
                # the desktop's own key: the picker asks for a sign-in
                raise LockedCompany(company_keyring.LOCKED_MESSAGE)
            raise RuntimeError(company_file.NO_KEY_MESSAGE)
        # A wrong key is refused before the migration opens the file
        # writable, so it writes nothing (NEW-109).
        try:
            company_file.verify_key(db_path, key)
        except company_file.CompanyFileLocked as exc:
            raise RuntimeError(str(exc)) from exc

    # A file from before 2.29.0 (#769), or one last opened by a newer
    # SlowBooks Pro (W-186), is not migrated by this build: read as it
    # lies, refused with one sentence before anything opens it writable or
    # remembers it as the last company, and recorded where the wait for the
    # server reads its reasons.
    from app.services import migration_floor, startup_progress

    refused = migration_floor.file_refusal(db_path, key)
    if refused:
        startup_progress.refuse(refused, startup_progress_path())
        migration_floor.refuse(refused)

    # A second launch while the app is already open would lose the fight
    # for the port and fail confusingly -- say what's actually wrong.
    if _server_already_running(port):
        raise RuntimeError(PORT_TAKEN_MESSAGE)

    db_url = "sqlite:///" + db_path.as_posix()
    if persist:
        set_env_value("DATABASE_URL", db_url)
        company_service.set_last_opened(filename)

    migrate(db_url, output=output, key=key)
    return _start_and_wait(db_url, port, output, bind_host, key, on_progress)


def _start_and_wait(
    db_url: str, port: int, output, bind_host: str, key, on_progress
) -> subprocess.Popen:
    """Start the server on a file already at this build's schema and wait
    for it to answer; the server, or a RuntimeError with the sentence."""
    from app.services import startup_progress

    progress_path = startup_progress_path()
    startup_progress.clear(progress_path)  # a note from an earlier run
    if on_progress is not None:
        on_progress("")
    proc = start_server(db_url, port, output=output, bind_host=bind_host, key=key)
    # 0.0.0.0 includes loopback; a specific interface bind does not.
    health_host = "127.0.0.1" if bind_host in ("127.0.0.1", "0.0.0.0") else bind_host
    if not wait_for_health(
        proc,
        port,
        host=health_host,
        progress_path=progress_path,
        on_progress=on_progress,
    ):
        stop_server(proc)
        state = startup_progress.read(progress_path)
        refused = startup_progress.reason(state)
        if refused:
            # the server said why it will not open the file (#769)
            raise RuntimeError(refused)
        # this copy's own server is stopped, so whoever answers now took the
        # port after the look above
        if _server_already_running(port):
            raise RuntimeError(PORT_TAKEN_MESSAGE)
        last = startup_progress.describe(state)
        raise RuntimeError(
            f"Server did not become healthy on port {port}. "
            + (
                f"Its last start-up step was: {last} "
                f"(see {progress_path.name} in the data folder). "
                if last
                else ""
            )
            + "The server's own message is in launcher.log in the data folder "
            "(a setting in .env it refuses is named there); otherwise check for "
            "another app using the port, then try again."
        )
    # it serves the company: stopping it from here asks for the backup at
    # close first (#1538)
    try:
        proc._slowbooks_served = True
    except AttributeError:
        pass  # a stand-in a test made
    return proc


def install_has_firm() -> bool:
    """Whether this install has a firm profile (#1961). One that cannot be
    read still counts: the window then opens on the firm's sign-in page,
    which says so, and never on the list of company files."""
    from app.services import firm_store

    try:
        return firm_store.load(assume_supported=True) is not None
    except firm_store.FirmError:
        return True
    except Exception:
        return False


def launch_firm(port: int, output=None, on_progress=None) -> subprocess.Popen:
    """Start the window's server for a firm's install: on the firm's home
    file (no company), serving every company on the list to whoever signs
    in and is in it. Each company is brought to this version first, the way
    launch_company brings the one it opens; one that cannot be is named in
    launcher.log and refused by the server until it can. Nothing is
    remembered as "the last company", and .env keeps its DATABASE_URL."""
    from app.services import firm_window

    if _server_already_running(port):
        raise RuntimeError(PORT_TAKEN_MESSAGE)
    home = firm_window.ensure_home(get_data_dir())
    db_url = "sqlite:///" + home.as_posix()
    migrate(db_url, output=output)
    skipped = _migrate_other_companies(
        firm_window.HOME_FILE,
        output=output,
        keys=_FIRM_WINDOW.get("keys") or {},
        own_key_note=(
            "{file} is encrypted under a key of its own: a firm administrator "
            "unlocks it under Settings, Firm."
        ),
    )
    if skipped:
        print(f"The firm's window: {len(skipped)} company file(s) not opened yet.")
    _FIRM_WINDOW["on"] = True
    try:
        return _start_and_wait(db_url, port, output, "127.0.0.1", None, on_progress)
    except Exception:
        _FIRM_WINDOW["on"] = False
        raise


# ---------------------------------------------------------------------------
# Company picker (pywebview window, later reused for the app itself)
# ---------------------------------------------------------------------------

PICKER_HTML = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>@PRODUCT_NAME@</title>
<style>
  body { font-family: "Segoe UI", system-ui, sans-serif; background: #f4f6f8;
         margin: 0; display: flex; justify-content: center; }
  .wrap { max-width: 460px; width: 100%; padding: 40px 24px; }
  .pw-eye-wrap { position: relative; display: block; }
  .pw-eye-wrap > input { width: 100%; padding-right: 34px; box-sizing: border-box; }
  .pw-eye { position: absolute; right: 4px; top: 50%; transform: translateY(-50%); width: 26px; height: 26px; padding: 0; border: 0; border-radius: 4px; background: transparent; color: #667; cursor: pointer; font-size: 15px; line-height: 1; }
  .pw-eye[aria-pressed="true"], .pw-eye:hover { color: #1a2b3c; }
  .pw-eye:focus-visible { outline: 2px solid #a37a29; outline-offset: 1px; }  /* the theme's --focus-ring (#1020) */
  h1 { font-size: 22px; margin: 0 0 4px; color: #1a2b3c; }
  .sub { color: #667; font-size: 13px; margin-bottom: 24px; }
  .company { background: #fff; border: 1px solid #d8dee4; border-radius: 8px;
             padding: 14px 16px; margin-bottom: 10px; cursor: pointer;
             display: flex; justify-content: space-between; align-items: center; }
  .company:hover { border-color: #2f6fed; box-shadow: 0 1px 4px rgba(47,111,237,.15); }
  .company .logo { flex: none; width: 96px; height: 40px; object-fit: contain; margin-right: 14px; }
  .company .logo + div { flex: 1; min-width: 0; }
  .company .name { font-weight: 600; color: #1a2b3c; }
  .company .file { font-size: 11px; color: #99a; }
  .company .note { font-size: 12px; color: #a0522d; margin-top: 4px; line-height: 1.4; }
  .company.missing { cursor: default; }
  .company.missing:hover { border-color: #d8dee4; box-shadow: none; }
  .company.missing .name { color: #778; }
  .company .remove { flex: none; margin-left: 12px; padding: 6px 10px; border: 1px solid #c6ccd4; border-radius: 6px;
                     background: #e8ecf1; color: #1a2b3c; font-size: 12px; font-weight: 600; cursor: pointer; }
  .company .remove:focus-visible { outline: 2px solid #a37a29; outline-offset: 1px; }
  .open { color: #2f6fed; font-size: 12px; font-weight: 600; }
  /* the row's own control for the keyboard and a screen reader (#1705),
     drawn as the plain words it was */
  button.open { margin: 0; padding: 0; border: 0; background: none; font-family: inherit;
                line-height: inherit; cursor: pointer; }
  button.open:focus-visible { outline: 2px solid #a37a29; outline-offset: 3px; border-radius: 2px; }
  .newco { margin-top: 20px; background: #fff; border: 1px dashed #b9c2cc;
           border-radius: 8px; padding: 16px; }
  .newco label { display: block; font-size: 12px; color: #334; margin: 10px 0 3px; }
  .newco select { background: #fff; color: #1a2b3c; }
  .newco input, .newco select { width: 100%; box-sizing: border-box; padding: 8px 10px;
                 border: 1px solid #c6ccd4; border-radius: 6px; font-size: 14px; }
  .newco button { margin-top: 10px; width: 100%; padding: 9px; border: 0;
                  border-radius: 6px; background: #2f6fed; color: #fff;
                  font-size: 14px; font-weight: 600; cursor: pointer; }
  .newco button:disabled { background: #a9bce0; cursor: default; }
  .newco button.alt { background: #e8ecf1; color: #1a2b3c; }
  .newco button.alt:disabled { background: #eef1f4; color: #99a; }
  .newco .hint { font-size: 12px; color: #667; margin: 6px 0 0; line-height: 1.4; }
  #backupkey { margin-top: 16px; background: #fff; border: 1px solid #d8dee4; border-radius: 8px; padding: 16px; }
  #backupkey h2 { font-size: 15px; margin: 0 0 4px; color: #1a2b3c; }
  #backupkey p { font-size: 12px; color: #556; margin: 0 0 10px; line-height: 1.5; }
  #backupkey label { display: block; font-size: 12px; color: #334; margin: 8px 0 3px; }
  #backupkey input { width: 100%; box-sizing: border-box; padding: 8px 10px;
                     border: 1px solid #c6ccd4; border-radius: 6px; font-size: 14px; }
  #backupkey .row { display: flex; gap: 8px; margin-top: 12px; }
  #backupkey button { flex: 1; padding: 9px; border: 0; border-radius: 6px; background: #2f6fed;
                      color: #fff; font-size: 14px; font-weight: 600; cursor: pointer; }
  #backupkey button.alt { background: #e8ecf1; color: #1a2b3c; }
  #backupkey button:disabled { background: #a9bce0; cursor: default; }
  #status { margin-top: 16px; font-size: 13px; color: #556; min-height: 18px; }
  #status.error { color: #c0392b; }
  .empty { color: #778; font-size: 13px; margin-bottom: 8px; }
  .office { margin-top: 20px; background: #fff; border: 1px solid #d8dee4; border-radius: 8px;
            padding: 14px 16px; font-size: 13px; line-height: 1.5; color: #1a2b3c; }
  .office h2 { font-size: 15px; margin: 0 0 6px; }
  .office ul { margin: 6px 0 10px 18px; padding: 0; }
  .office li { margin-bottom: 4px; }
  .office code { user-select: all; }
  .office button { padding: 9px 14px; border: 0; border-radius: 6px; background: #2f6fed; color: #fff;
                   font-size: 14px; font-weight: 600; cursor: pointer; }
  .office button.alt { background: #e8ecf1; color: #1a2b3c; border: 1px solid #c6ccd4; }
  .office button:disabled { opacity: .6; cursor: default; }
  .office button:focus-visible { outline: 2px solid #a37a29; outline-offset: 2px; }
  .office button.link { background: none; border: 0; padding: 0; color: #2f6fed; text-decoration: underline; cursor: pointer; font: inherit; border-radius: 0; }
  .office [hidden] { display: none !important; }
  #unlock { margin-top: 16px; background: #fff; border: 1px solid #d8dee4; border-radius: 8px; padding: 16px; }
  #unlock h2 { font-size: 15px; margin: 0 0 4px; color: #1a2b3c; }
  #unlock p { font-size: 12px; color: #556; margin: 0 0 10px; line-height: 1.5; }
  #unlock label { display: block; font-size: 12px; color: #334; margin: 8px 0 3px; }
  #unlock input { width: 100%; box-sizing: border-box; padding: 8px 10px;
                  border: 1px solid #c6ccd4; border-radius: 6px; font-size: 14px; }
  #unlock .row { display: flex; gap: 8px; margin-top: 12px; }
  #unlock button { flex: 1; padding: 9px; border: 0; border-radius: 6px; background: #2f6fed;
                   color: #fff; font-size: 14px; font-weight: 600; cursor: pointer; }
  #unlock button.alt { background: #e8ecf1; color: #1a2b3c; }
  #unlock button:disabled { background: #a9bce0; cursor: default; }
  #unlock .pw-eye, #unlock .pw-eye:disabled { flex: none; padding: 0; border-radius: 4px; background: transparent; color: #667; width: 26px; height: 26px; }
  #unlock .pw-eye[aria-pressed="true"], #unlock .pw-eye:hover { color: #1a2b3c; }
  #unlock .switch { font-size: 12px; color: #2f6fed; cursor: pointer; background: none; border: 0;
                    padding: 0; margin-top: 10px; text-decoration: underline; flex: none; font-weight: 400; }
</style>
</head>
<body>
<div class="wrap">
  <h1>@PRODUCT_NAME@</h1>
  <div class="sub">Choose a company to open, create a new one, or open a backup.</div>
  <div id="list"></div>
  <!-- A first run with no company yet (#1961): "several people" is
       answered here by Serve this office from this computer, through the
       launcher's own office_serving_state / serve_office /
       open_served_office. Every sentence shown is theirs. -->
  <section class="office" id="office" hidden aria-labelledby="office-h">
    <h2 id="office-h">Will several people work in these books?</h2>
    <div>One computer can serve the books to the whole office: everyone else opens @PRODUCT_NAME@ in a browser, with a sign-in and a role of their own. Just you on this computer? Create your company below.</div>
    <div id="office-refusal" hidden style="margin-top:8px;"><span id="office-refusal-text"></span>
      <button type="button" class="link" id="office-guide">The Server Edition guide</button> has the steps.</div>
    <div id="office-ask" hidden style="margin-top:10px;">
      <button type="button" id="office-btn">Serve this office from this computer&hellip;</button>
    </div>
    <div id="office-sure" hidden style="margin-top:10px;">
      <div>Here is what happens:</div>
      <ul id="office-what"></ul>
      <div id="office-warning" hidden style="margin-bottom:8px;"><strong id="office-warning-text"></strong></div>
      <button type="button" class="alt" id="office-no">Cancel</button>
      <button type="button" id="office-yes">Serve this office</button>
    </div>
    <div id="office-said" role="status" aria-live="polite" style="margin-top:8px;"></div>
    <div id="office-done" hidden>
      <div>Give the office this address; they open it in a browser:</div>
      <ul id="office-addresses"></ul>
      <div>On this computer, @PRODUCT_NAME@ is now in your browser at <code id="office-local"></code>. This window closes.</div>
      <ul id="office-notes"></ul>
      <button type="button" id="office-open" style="margin-top:8px;">Open @PRODUCT_NAME@ in my browser</button>
    </div>
  </section>
  <section id="firm-ask" class="office" hidden aria-labelledby="firm-ask-title">
    <h2 id="firm-ask-title">One business, or many clients?</h2>
    <div>For one business, name its company below. A bookkeeping or accounting firm with many clients sets up a firm profile first: your staff sign in once, and each opens only the clients' books they work in.</div>
    <button type="button" id="firm-ask-btn" style="margin-top:8px;" onclick="openFirm()">Many clients: set up a firm</button>
  </section>
  <section id="firm-again" class="office" hidden>
    <button type="button" onclick="openFirm()">Try again</button>
  </section>
  <div class="newco">
    <p class="hint" id="firm-adds" hidden></p>
    <input id="newname" placeholder="New company name (e.g. Acme Consulting)">
    <label for="newtype">Company Type</label>
    <select id="newtype">
      <option value="business" selected>Business</option>
      <option value="nonprofit">Nonprofit</option>
      <option value="construction">Construction</option>
      <option value="real_estate">Real Estate</option>
    </select>
    <button id="createbtn" onclick="createCompany()">+ Create New Company</button>
    <button id="backupbtn" class="alt" onclick="openBackup('')">Open a backup…</button>
    <p class="hint">It starts with the backups made on this computer, if there are any. The backup you open, from here or from another computer, is added to the list as a company of its own.</p>
  </div>
  <div id="backupkey" hidden>
    <h2>Open an encrypted backup</h2>
    <p>An encrypted backup opens with the recovery key it was made under, and the company stays encrypted under that key.</p>
    <label for="backupkey-key">Recovery key</label>
    <input id="backupkey-key" autocomplete="off" placeholder="ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567" spellcheck="false">
    <div class="row">
      <button id="backupkey-btn" onclick="openBackup(document.getElementById('backupkey-key').value)">Open the backup</button>
      <button class="alt" onclick="hideBackupKey()">Cancel</button>
    </div>
  </div>
  <div id="unlock" hidden>
    <h2 id="unlock-title">Unlock the company file</h2>
    <p>This company file is encrypted. Sign in as an administrator to open it, or enter its recovery key.</p>
    <div id="unlock-signin">
      <label for="unlock-user">Username</label>
      <input id="unlock-user" autocomplete="username" list="unlock-admins">
      <datalist id="unlock-admins"></datalist>
      <label for="unlock-pass">Password</label>
      <span class="pw-eye-wrap"><input id="unlock-pass" type="password" autocomplete="current-password" autocapitalize="off" autocorrect="off" spellcheck="false"><button type="button" class="pw-eye" id="unlock-eye" aria-pressed="false" aria-label="Show password" title="Show password" onclick="toggleEye()"><svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false"><path d="M12 5C6.5 5 2.3 9.3 1 12c1.3 2.7 5.5 7 11 7s9.7-4.3 11-7c-1.3-2.7-5.5-7-11-7z" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="12" cy="12" r="3.2" fill="none" stroke="currentColor" stroke-width="2"/></svg></button></span>
    </div>
    <div id="unlock-recovery" hidden>
      <label for="unlock-key">Recovery key</label>
      <input id="unlock-key" autocomplete="off" placeholder="ABCD-EFGH-IJKL-MNOP-QRST-UVWX-YZ23-4567" spellcheck="false">
    </div>
    <div class="row">
      <button id="unlock-btn" onclick="unlock()">Unlock and open</button>
      <button class="alt" onclick="hideUnlock()">Cancel</button>
    </div>
    <button class="switch" id="unlock-switch" onclick="switchUnlock()">Use the recovery key instead</button>
  </div>
  <div id="status"></div>
</div>
<script>
var unlocking = null;  // the file waiting for its key
var EYE_ON = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false"><path d="M12 5C6.5 5 2.3 9.3 1 12c1.3 2.7 5.5 7 11 7s9.7-4.3 11-7c-1.3-2.7-5.5-7-11-7z" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="12" cy="12" r="3.2" fill="none" stroke="currentColor" stroke-width="2"/></svg>';
var EYE_OFF = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false"><path d="M12 5C6.5 5 2.3 9.3 1 12c1.3 2.7 5.5 7 11 7s9.7-4.3 11-7c-1.3-2.7-5.5-7-11-7z" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="12" cy="12" r="3.2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M4 20L20 4" stroke="currentColor" stroke-width="2"/></svg>';
function setEye(show) {  // the show-password eye (#970, #997): the field and the button agree
  var i = document.getElementById('unlock-pass'), b = document.getElementById('unlock-eye');
  i.type = show ? 'text' : 'password';
  b.setAttribute('aria-pressed', show ? 'true' : 'false');
  b.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
  b.title = b.getAttribute('aria-label');
  b.innerHTML = show ? EYE_OFF : EYE_ON;
}
function toggleEye() { setEye(document.getElementById('unlock-pass').type === 'password'); }
function showUnlock(file, name, admins) {
  unlocking = file;
  document.getElementById('unlock-title').textContent = 'Unlock ' + (name || 'the company file');
  document.getElementById('unlock-admins').innerHTML = (admins || []).map(function (a) { return '<option value="' + esc(a) + '">'; }).join('');
  if ((admins || []).length === 1) document.getElementById('unlock-user').value = admins[0];
  document.getElementById('unlock-pass').value = '';
  setEye(false);
  document.getElementById('unlock-key').value = '';
  document.getElementById('unlock').hidden = false;
  setStatus('');
  (document.getElementById('unlock-user').value ? document.getElementById('unlock-pass') : document.getElementById('unlock-user')).focus();
}
function hideUnlock() {
  unlocking = null;
  document.getElementById('unlock').hidden = true;
  setBusy(false);
}
function switchUnlock() {
  var signin = document.getElementById('unlock-signin'), recovery = document.getElementById('unlock-recovery');
  var toRecovery = recovery.hidden;
  signin.hidden = toRecovery; recovery.hidden = !toRecovery;
  document.getElementById('unlock-switch').textContent = toRecovery ? 'Sign in as an administrator instead' : 'Use the recovery key instead';
  (toRecovery ? document.getElementById('unlock-key') : document.getElementById('unlock-user')).focus();
}
async function unlock() {
  if (!unlocking) return;
  var recovery = document.getElementById('unlock-recovery').hidden ? '' : document.getElementById('unlock-key').value;
  var user = document.getElementById('unlock-user').value, pass = document.getElementById('unlock-pass').value;
  if (!recovery && !(user && pass)) { setStatus('Enter the username and password, or the recovery key.', true); return; }
  var btn = document.getElementById('unlock-btn');
  btn.disabled = true;
  setStatus('Unlocking… this takes a moment.');
  var stopWatch = watchStartup();
  var result = await window.pywebview.api.unlock_company(unlocking, user, pass, recovery);
  stopWatch();
  if (result && result.success) {
    window.location.href = result.url;
    return;
  }
  setStatus((result && result.error) || 'Could not unlock the company file.', true);
  btn.disabled = false;
  document.getElementById('unlock-pass').value = '';
  setEye(false);
  (recovery ? document.getElementById('unlock-key') : document.getElementById('unlock-pass')).focus();
}
document.addEventListener('keydown', function (e) {
  if (e.key === 'Enter' && !document.getElementById('unlock').hidden && e.target.closest('#unlock') && !e.target.closest('.pw-eye')) unlock();  // Enter on the eye only toggles it (#989)
});
function setStatus(msg, isError) {
  const el = document.getElementById('status');
  el.textContent = msg || '';
  el.className = isError ? 'error' : '';
}
// A big company file catches up once at its first start on a new version
// (#693); say what it is doing while the open waits.
function watchStartup() {
  var stopped = false;
  var timer = setInterval(async function () {
    try {
      var s = await window.pywebview.api.startup_status();
      // an answer that arrives after the open returned never covers the
      // sentence the page set then (a wrong recovery key's, say)
      if (!stopped && s && s.text) setStatus(s.text + '…');
    } catch (e) {}
  }, 1000);
  return function () { stopped = true; clearInterval(timer); };
}
function setBusy(busy) {
  document.getElementById('createbtn').disabled = busy;
  document.getElementById('backupbtn').disabled = busy;
  document.getElementById('backupkey-btn').disabled = busy;
  document.querySelectorAll('.company').forEach(function (el) {
    el.style.pointerEvents = busy ? 'none' : 'auto';
    el.style.opacity = busy ? '0.6' : '1';
  });
}
// Text for the page, in an element or inside a quoted attribute: a company
// name can come from a backup file, so quotes are escaped too.
function esc(s) {
  return (s == null ? '' : String(s))
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
async function refresh() {
  const info = await window.pywebview.api.list_companies();
  const list = document.getElementById('list');
  if (info.firm) {
    // a firm's install: no company is named here; the firm's sign-in opens
    document.querySelector('.sub').textContent = 'Opening the sign-in page\u2026';
    document.querySelector('.newco').hidden = true;
    document.getElementById('office').hidden = true;
    list.innerHTML = '';
    autoOpenTried = true;
    await openFirm();
    return;
  }
  document.getElementById('firm-ask').hidden = !(info.firm_offer && !info.companies.length);
  // a firm's install: a firm administrator adds a company, from inside one
  var firmAdds = document.getElementById('firm-adds');
  firmAdds.textContent = info.firm_adds || '';
  firmAdds.hidden = !info.firm_adds;
  ['newname', 'newtype', 'createbtn'].forEach(function (id) {
    document.getElementById(id).hidden = !!info.firm_adds;
  });
  var typeLabel = document.querySelector('label[for="newtype"]');
  if (typeLabel) typeLabel.hidden = !!info.firm_adds;
  if (!info.companies.length) {
    list.innerHTML = '<div class="empty">No companies yet — create your first one below.</div>';
    showOffice();
    // the first list decides the automatic open, and it had nothing to open:
    // a company made from here is opened by createCompany alone. Left unset,
    // the list drawn after the create opened it too, and the two opens at
    // once failed with 'script' (2.35.0-rc.1 gate).
    autoOpenTried = true;
    return;
  }
  document.getElementById('office').hidden = true;
  list.innerHTML = info.companies.map(function (c) {
    const last = c.file === info.last_opened ? ' <span class="open">last opened</span>' : '';
    const sample = c.sample ? ' <span class="open">sample</span>'
      : c.sandbox ? ' <span class="open">sandbox</span>' : '';
    // a company whose file was deleted by hand (#1054): said so, and taken
    // off the list on request; nothing on disk is touched
    if (c.missing) {
      return '<div class="company missing" data-file="' + esc(c.file) + '">' +
        '<div><div class="name">' + esc(c.name) + '</div>' +
        '<div class="file">' + esc(c.file) + '</div>' +
        '<div class="note">Missing: the company file is no longer in the company folder.</div></div>' +
        '<button type="button" class="remove" data-remove="' + esc(c.file) + '">Remove from list</button></div>';
    }
    // its own logo, when the company turned it on (2.32.0): an image the
    // launcher read from the file, never markup of the company's own
    const logo = LOGO_URI.test(c.logo || '')
      ? '<img class="logo" src="' + c.logo + '" alt="' + esc(c.name) + '">' : '';
    return '<div class="company" data-file="' + esc(c.file) + '">' + logo +
      '<div><div class="name">' + esc(c.name) + sample + last + '</div>' +
      '<div class="file">' + esc(c.file) + '</div>' +
      (c.note ? '<div class="note">' + esc(c.note) + '</div>' : '') + '</div>' +
      '<button type="button" class="open" aria-label="Open ' + esc(c.name) + '">Open &rsaquo;</button></div>';
  }).join('');
  list.querySelectorAll('.company .logo').forEach(function (img) {
    img.addEventListener('error', function () { img.remove(); });
  });
  list.querySelectorAll('.company:not(.missing)').forEach(function (el) {
    // one handler for the row: its Open button's click, from the mouse or
    // from Enter or Space, reaches it too. While a company opens the mouse
    // is already kept off the rows; the keyboard is kept off here.
    el.onclick = function () { if (el.style.pointerEvents === 'none') return; openCompany(el.getAttribute('data-file'), el.querySelector('.name').firstChild.textContent); };
  });
  list.querySelectorAll('.company.missing .remove').forEach(function (btn) {
    btn.onclick = function () { removeFromList(btn.getAttribute('data-remove'), btn.closest('.company').querySelector('.name').textContent); };
  });
  // First launch of the window: straight into the last company. The
  // sign-in screen it lands on offers "Choose a different company", and
  // Sign out comes back here with auto_open off. Once only: the list
  // drawn again after a Remove from list does not open anything.
  const last = !autoOpenTried && info.companies.find(function (c) { return c.file === info.last_opened && !c.missing; });
  if (info.auto_open && last) {
    openCompany(last.file, last.name);
  }
  autoOpenTried = true;
}
var autoOpenTried = false;
// ----- a first run with no company: Serve this office from this computer -----
var officeState = null;
function officeLines(id, lines) {
  var ul = document.getElementById(id);
  ul.textContent = '';
  (lines || []).forEach(function (line) {
    var li = document.createElement('li');
    var code = id === 'office-addresses' ? document.createElement('code') : null;
    (code || li).textContent = line;
    if (code) li.appendChild(code);
    ul.appendChild(li);
  });
}
function officeShow(which) {
  ['office-refusal', 'office-ask', 'office-sure', 'office-done'].forEach(function (id) {
    document.getElementById(id).hidden = id !== which;
  });
}
async function showOffice() {
  var box = document.getElementById('office');
  var api = window.pywebview && window.pywebview.api;
  if (!api || typeof api.office_serving_state !== 'function') { box.hidden = true; return; }
  var st;
  try { st = await api.office_serving_state(); } catch (e) { box.hidden = true; return; }
  if (!st || st.served) { box.hidden = true; return; }
  officeState = st;
  document.getElementById('office-said').textContent = '';
  // why not here (a Mac, Linux, a copy installed for one user), or that an
  // administrator signs in first when this computer has company files
  var refusal = st.refusal || (st.needs_sign_in ? st.sign_in_first : '');
  if (refusal) {
    // the line ends by naming the guide itself, so the sentence's own
    // "The guide has the steps." is not said a second time
    refusal = refusal.replace(/\s*The guide has the steps\.\s*$/, '');
    document.getElementById('office-refusal-text').textContent = refusal;
    officeShow('office-refusal');
  } else {
    officeShow('office-ask');
  }
  box.hidden = false;
}
document.getElementById('office-guide').onclick = function () {
  var url = (officeState && officeState.guide) || '';
  if (url) window.pywebview.api.open_external(url);
};
document.getElementById('office-btn').onclick = function () {
  officeLines('office-what', officeState.what_will_happen);
  document.getElementById('office-warning-text').textContent = officeState.warning || '';
  document.getElementById('office-warning').hidden = !officeState.warning;
  officeShow('office-sure');
  document.getElementById('office-no').focus();
};
document.getElementById('office-no').onclick = function () {
  officeShow('office-ask');
  document.getElementById('office-btn').focus();
};
document.getElementById('office-yes').onclick = async function () {
  var yes = document.getElementById('office-yes'), no = document.getElementById('office-no');
  var said = document.getElementById('office-said');
  yes.disabled = no.disabled = true;
  setBusy(true);
  said.textContent = 'Waiting for Windows…';
  var result;
  try { result = await window.pywebview.api.serve_office(''); } catch (e) { result = null; }
  yes.disabled = no.disabled = false;
  setBusy(false);
  if (!result) {
    said.textContent = '@PRODUCT_NAME@ did not get an answer. Nothing more was done.';
    officeShow('office-ask');
    return;
  }
  said.textContent = result.message || '';
  if (result.state === 'serving') {
    officeLines('office-addresses', result.addresses);
    officeLines('office-notes', result.notes);
    document.getElementById('office-local').textContent = result.local_address || '';
    officeShow('office-done');
    document.getElementById('office-open').focus();
    return;
  }
  // declined, refused or failed: said above, and the way in is as it was
  await showOffice();
  said.textContent = result.message || '';
};
document.getElementById('office-open').onclick = async function () {
  var out = await window.pywebview.api.open_served_office();
  if (out && out.success === false) document.getElementById('office-said').textContent = out.error || '';
};
// a logo as the launcher reads it: a data: image of a logo's own types
var LOGO_URI = new RegExp('^data:image/(png|jpeg|gif|webp|svg[+]xml);base64,[A-Za-z0-9+/=]+$');
async function removeFromList(file, name) {
  const result = await window.pywebview.api.remove_from_list(file);
  if (result && result.success) {
    setStatus('Removed ' + (name || file) + ' from the list. Nothing in the company folder was changed.');
  } else {
    setStatus((result && result.error) || 'Could not remove the company from the list.', true);
  }
  await refresh();
}
// The window on a firm's install, and "Many clients" on a new one: the
// firm's own server, at its sign-in page.
async function openFirm() {
  if (opening) return;
  opening = true;
  setBusy(true);
  setStatus('Opening @PRODUCT_NAME@… the first open can take a minute.');
  const stopWatch = watchStartup();
  var result = null;
  try { result = await window.pywebview.api.open_firm(); } catch (e) { result = null; }
  stopWatch();
  opening = false;
  if (result && result.success) { window.location.href = result.url; return; }
  setBusy(false);
  setStatus((result && result.error) || '@PRODUCT_NAME@ could not start. Close it and open it again.', true);
  var again = document.getElementById('firm-again');
  if (again) again.hidden = false;
}
var opening = false;
async function openCompany(file, name) {
  // one open at a time: a second call while one is under way does nothing
  if (opening) return;
  opening = true;
  try { await openCompanyOnce(file, name); } finally { opening = false; }
}
async function openCompanyOnce(file, name) {
  setBusy(true);
  // Name the company: the list greys out while this runs, and a greyed list
  // with a generic line read as "all companies unavailable" (2.14.0 gate).
  setStatus('Opening ' + (name || 'company') + '… first open can take a minute.');
  const stopWatch = watchStartup();
  const result = await window.pywebview.api.open_company(file);
  stopWatch();
  if (result && result.success) {
    // Navigate from JS, only AFTER the call above has resolved -- doing
    // this from Python instead (mid-call) would navigate the window
    // away before pywebview can deliver the return value to this very
    // page, throwing 'window.pywebview._returnValuesCallbacks... is
    // not a function' in a background thread.
    window.location.href = result.url;
  } else if (result && result.locked) {
    // the desktop's own key (#290): an administrator's sign-in, or the
    // recovery key, unlocks it here
    showUnlock(file, name, result.admins);
  } else {
    setStatus((result && result.error) || 'Could not open company.', true);
    setBusy(false);
  }
}
// Open a backup (#1312): the system's Open dialog picks the file, the
// launcher checks it and adds it to the list as a company of its own, then
// opens it at its sign-in screen. An encrypted backup asks for its recovery
// key here and is sent again with it; the file chosen is kept by the
// launcher, so the dialog is not shown twice.
function hideBackupKey() {
  document.getElementById('backupkey').hidden = true;
  document.getElementById('backupkey-key').value = '';
  // Cancel takes the box's sentence with it (a wrong key's included), as
  // Cancel in the Open dialog does
  setStatus('');
}
async function openBackup(recovery) {
  recovery = (recovery || '').trim();
  hideUnlock();
  setBusy(true);
  setStatus(recovery ? 'Opening the backup…' : 'Choose the backup file…');
  const stopWatch = watchStartup();
  let result;
  try {
    result = await window.pywebview.api.open_backup(recovery);
  } catch (e) {
    result = { success: false, error: 'Could not open the backup.' };
  }
  stopWatch();
  if (result && result.success) {
    window.location.href = result.url;
    return;
  }
  setBusy(false);
  if (result && result.cancelled) { setStatus(''); return; }
  if (result && result.needs_key) {
    document.getElementById('backupkey').hidden = false;
    document.getElementById('backupkey-key').focus();
    setStatus(result.error, Boolean(recovery));
    return;
  }
  hideBackupKey();
  setStatus((result && result.error) || 'Could not open the backup.', true);
  if (result && result.added) await refresh();
}
document.addEventListener('keydown', function (e) {
  if (e.key === 'Enter' && e.target && e.target.id === 'backupkey-key') openBackup(e.target.value);
});
async function createCompany() {
  const name = document.getElementById('newname').value.trim();
  if (!name) { setStatus('Enter a company name first.', true); return; }
  setBusy(true);
  setStatus('Creating "' + name + '"… this takes a moment.');
  const result = await window.pywebview.api.create_company(name, document.getElementById('newtype').value);
  if (!result.success) {
    setStatus(result.error || 'Could not create company.', true);
    setBusy(false);
    return;
  }
  // The company is made and on the list from here, whatever the open that
  // follows does: when the open failed, the list still read "No companies
  // yet" and the name was refused as taken (N1-2, the 2.33.3 gate).
  await refresh();
  setBusy(true);
  setStatus('Created. Opening…');
  await openCompany(result.file, name);
}
// Text size (#813): the size the company's pages keep, as CSS zoom, and
// Ctrl + / Ctrl − / Ctrl 0 (Cmd on a Mac) and Ctrl + wheel step it here
// as they do there (text_size.js, desktop_shim.js).
var SIZES = [100, 115, 125, 150], textSize = 100;
function applyTextSize(size) {
  textSize = SIZES.indexOf(size) >= 0 ? size : 100;
  document.documentElement.style.zoom = textSize === 100 ? '' : String(textSize / 100);
}
function stepTextSize(direction) {
  var i = direction === 0 ? 0 : Math.max(0, Math.min(SIZES.length - 1, SIZES.indexOf(textSize) + direction));
  applyTextSize(SIZES[i]);
  try { window.pywebview.api.set_text_size(textSize); } catch (e) {}
}
document.addEventListener('keydown', function (e) {
  if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
  var d = (e.key === '=' || e.key === '+' || e.code === 'NumpadAdd') ? 1
    : (e.key === '-' || e.key === '_' || e.code === 'NumpadSubtract') ? -1 : e.key === '0' ? 0 : null;
  if (d === null) return;
  e.preventDefault();
  stepTextSize(d);
}, true);
var wheelAt = 0;
window.addEventListener('wheel', function (e) {
  if (!(e.ctrlKey || e.metaKey)) return;
  e.preventDefault();
  if (Date.now() - wheelAt < 250 || !e.deltaY) return;
  wheelAt = Date.now();
  stepTextSize(e.deltaY < 0 ? 1 : -1);
}, { passive: false, capture: true });
window.addEventListener('pywebviewready', function () {
  try {
    window.pywebview.api.text_size().then(function (r) { applyTextSize(r && r.size); }, function () {});
  } catch (e) {}
});
// Switch company waits for an AI assistant's request still running in the
// company left (#1401): the list waits with it, and says so.
async function waitForClose() {
  var waited = false;
  for (;;) {
    var r = null;
    try { r = await window.pywebview.api.closing(); } catch (e) { r = null; }
    if (!r || !r.closing) {
      if (waited) setBusy(false);
      if (r && r.text) setStatus(r.text, true);
      else if (waited) setStatus('');
      return;
    }
    waited = true;
    setBusy(true);
    setStatus(r.text);
    await new Promise(function (ok) { setTimeout(ok, 500); });
  }
}
window.addEventListener('pywebviewready', refresh);
window.addEventListener('pywebviewready', waitForClose);
</script>
</body>
</html>
""".replace("@PRODUCT_NAME@", _html_escape(PRODUCT_NAME))


def _documents_dir() -> Path:
    """The user's Documents folder, or home when the account has none.

    On Windows the real folder is asked of the shell: with OneDrive
    "Known Folder Move" it lives under OneDrive, and ~/Documents may be
    absent or an empty leftover. Elsewhere ~/Documents is the convention.
    This is only a location; whether the app may WRITE there is a
    separate question that only a write can answer (see _save_report).
    """
    if sys.platform == "win32":
        try:
            import ctypes

            # FOLDERID_Documents {FDD39AD0-238F-46AF-ADB4-6C85480369C7}
            fid = (ctypes.c_byte * 16)(
                *bytes.fromhex("D09AD3FD8F23AF46ADB46C85480369C7")
            )
            out = ctypes.c_wchar_p()
            if (
                ctypes.windll.shell32.SHGetKnownFolderPath(
                    ctypes.byref(fid), 0, None, ctypes.byref(out)
                )
                == 0
                and out.value
            ):
                path = Path(out.value)
                ctypes.windll.ole32.CoTaskMemFree(out)
                return path
        except Exception:
            pass
    docs = Path.home() / "Documents"
    return docs if docs.is_dir() else Path.home()


def _cloud_sync_service(folder: Path, environ=None, platform: str | None = None) -> str:
    """The service that syncs ``folder`` to the cloud ("OneDrive"), or "".

    Windows: OneDrive's own program names its folders in the environment
    (one variable for a personal account, one for a work account, and
    OneDrive for either), and a folder inside one of them is synced. Real
    paths are compared, so a link or a different case does not hide it. Only
    with none of the variables set is the folder's name read instead: a part
    beginning "OneDrive" ("OneDrive - Harbor Light").

    A Mac may keep Documents in iCloud, but nothing here can tell that
    dependably, so nothing is said there (#1708)."""
    if (platform or sys.platform) != "win32":
        return ""
    environ = os.environ if environ is None else environ

    def _real(path) -> Path:
        return Path(os.path.normcase(os.path.realpath(str(path))))

    roots = [
        root
        for name in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")
        if (root := (environ.get(name) or "").strip())
    ]
    if roots:
        real = _real(folder)
        inside = any(real.is_relative_to(_real(root)) for root in roots)
    else:
        parts = re.split(r"[\\/]", str(folder))
        inside = any(part.lower().startswith("onedrive") for part in parts)
    return "OneDrive" if inside else ""


def _saved_result(dest: Path, note: str | None) -> dict:
    """What a save tells the page: the path, the note when Documents refused
    the file, and the service that syncs the folder, when one does."""
    result = {"success": True, "path": str(dest)}
    if note:
        result["note"] = note
    synced = _cloud_sync_service(dest.parent)
    if synced:
        result["synced_by"] = synced
    return result


def _backup_dialog_folder() -> Path:
    """Where the first screen's "Open a backup…" dialog starts (#1708): the
    app's own backups folder, which sits in a hidden place nobody can browse
    to, once it holds a backup. With none there (a new computer, given a
    backup from an old one) it is Downloads, then home. Decided here: the
    page never names a folder."""
    backups = get_data_dir() / "backups"
    try:
        if any(
            p.suffix.lower() == ".db" and not p.name.startswith(".")
            for p in backups.iterdir()
        ):
            return backups.resolve()
    except OSError:
        pass  # no folder yet, or one that cannot be read
    downloads = Path.home() / "Downloads"
    return downloads if downloads.is_dir() else Path.home()


def _fallback_reports_dir(folder: str = "Reports") -> Path:
    """Where Save PDF lands when the Documents folder refuses the write:
    the app's own data directory, which no folder-protection feature
    guards (Application Support on macOS, LOCALAPPDATA on Windows)."""
    return get_data_dir() / folder


# What a customer, vendor or donor is sent — as against a report about the
# books — known by the name the server gives the PDF ("Invoice_1002.pdf",
# "Statement_Acme Diner.pdf"). Invoices and statements used to land in
# .../Reports beside the P&L (macbase1, F24); they go to a Documents folder
# beside it.
_DOCUMENT_KINDS = frozenset(
    {
        "invoice",
        "salesreceipt",
        "estimate",
        "statement",
        "creditmemo",
        "pledge",
        "donationreceipt",
        "acknowledgment",
        "givingstatement",
        "givingstatements",
        "check",
        "purchaseorder",
        "po",
        "bill",
        "vendorcredit",
    }
)


def _given_folder(folder: str) -> str:
    """The folder a page asked for, when it is one of the two the app
    saves into: an attachment (a receipt, a W-4) is a document, whatever
    its own name."""
    return folder if folder in ("Documents", "Reports") else ""


def _folder_for(filename: str) -> str:
    """The folder for a PDF: Documents for a document someone is sent,
    Reports for everything else."""
    # the kind is the name's first word, read off the stem: "Check.pdf" (a
    # check with no number) is a check too (2.24.1 gate, NEW-168)
    stem = Path(str(filename or "")).stem
    kind = stem.split("_", 1)[0].replace("-", "").lower()
    return "Documents" if kind in _DOCUMENT_KINDS else "Reports"


def _write_unique(folder: Path, name: str, data: bytes) -> Path:
    """Write ``data`` as ``name`` under ``folder`` without overwriting:
    a " (2)", " (3)" suffix when the name is taken."""
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / name
    stem, suffix = dest.stem, dest.suffix
    n = 2
    while dest.exists():
        dest = folder / f"{stem} ({n}){suffix}"
        n += 1
    dest.write_bytes(data)
    return dest


def _folder_permission_remedy(folder: Path) -> str:
    """One sentence telling the user how to let the app into ``folder``.
    macOS: TCC "Files and Folders" consent (per app, remembered after the
    first prompt). Windows: Defender's Controlled Folder Access is the
    usual cause. Linux: a plain permission problem."""
    if sys.platform == "darwin":
        return (
            "To allow it, open System Settings > Privacy & Security > "
            f"Files and Folders > SlowBooks Pro and turn on {folder.name} Folder."
        )
    if sys.platform == "win32":
        return (
            "If Controlled Folder Access is on, allow SlowBooks Pro under "
            "Windows Security > Virus & threat protection > Ransomware protection."
        )
    return f"Check the permissions on {folder}."


def _save_report(
    name: str, data: bytes, folder: str = "Reports"
) -> tuple[Path, str | None]:
    """Save a report PDF where the user can find it.

    Documents/SlowBooks Pro/<folder> first — Reports, or Documents for an
    invoice or statement (_folder_for). Existence of the Documents
    folder says nothing about permission -- on macOS the system decides
    per application (a consent prompt on first use; a denial is
    remembered), on Windows Controlled Folder Access can block it -- so
    the write itself is the test. When it is refused the file goes to
    the app's data directory instead and the second value is a note for
    the user saying so, naming both folders and the remedy. Any other
    failure propagates.
    """
    preferred = _documents_dir() / "SlowBooks Pro" / folder
    try:
        return _write_unique(preferred, name, data), None
    except PermissionError:
        dest = _write_unique(_fallback_reports_dir(folder), name, data)
        note = (
            f"SlowBooks Pro was not allowed to write to {preferred}, so the "
            f"file was saved to {dest.parent} instead. "
            + _folder_permission_remedy(_documents_dir())
        )
        return dest, note


# Files a report's Save As put outside the app's own folders since it
# started, so "Show in folder" and "Open in" work for them too, and the
# folder the last one went to, where the next Save As opens. Neither is
# written down: a new start opens in Reports again.
_SAVED_AS: set[Path] = set()
_SAVE_AS_TYPES = (".pdf", ".csv")
_last_save_as_folder: Path | None = None


def _save_as(window, name: str, data: bytes) -> Path | None:
    """Save a report where the person picks, in the system's Save dialog.
    None when they dismiss it, with nothing written."""
    global _last_save_as_folder
    import webview

    if window is None:
        raise RuntimeError("no window")
    suffix = Path(name).suffix
    # A report is saved as a PDF or a CSV, and Save As writes nothing else:
    # the file's kind comes from the page, and this is the one save that can
    # leave the app's own folders.
    if suffix.lower() not in _SAVE_AS_TYPES:
        raise ValueError("Save As saves a report as a PDF or a CSV file.")
    start = next(
        (
            folder
            for folder in (
                _last_save_as_folder,
                _documents_dir() / "SlowBooks Pro" / "Reports",
                _documents_dir(),
            )
            if folder is not None and folder.is_dir()
        ),
        Path.home(),
    )
    picked = window.create_file_dialog(
        webview.SAVE_DIALOG,
        directory=str(start),
        save_filename=name,
        file_types=(f"{suffix[1:].upper()} file (*{suffix})",),
    )
    if not picked:
        return None
    dest = Path(picked[0] if isinstance(picked, (list, tuple)) else picked)
    try:
        if dest.suffix.lower() == suffix.lower():
            # the dialog asked before an existing file is replaced
            dest.write_bytes(data)
        else:
            # "TB 12.31.2025" is a name with dots, not a .2025 file. The
            # dialog asked about the name as typed, so the full name never
            # replaces a file.
            dest = _write_unique(dest.parent, dest.name + suffix, data)
    except PermissionError as exc:
        raise PermissionError(
            f"SlowBooks Pro could not write to {dest}. If the file is open in "
            "another program, close it there and try again."
        ) from exc
    _SAVED_AS.add(dest.resolve())
    _last_save_as_folder = dest.parent
    return dest


def _safe_temp_filename(title: str, suffix: str) -> str:
    """Derive a safe filename for a transient viewer file from a title
    string the caller does not fully control (a document's own title,
    e.g. an invoice number). No path separators, no traversal, ASCII
    letters/digits/dash/underscore only, bounded length."""
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", title or "document").strip("-")
    if not slug:
        slug = "document"
    return slug[:80] + suffix


def _saved_document_roots() -> tuple[Path, ...]:
    """The folders the app saves into when asked to: Documents/SlowBooks Pro
    (its Reports and Documents), and the app-data folders a refused
    Documents write falls back to."""
    return (
        (_documents_dir() / "SlowBooks Pro").resolve(),
        _fallback_reports_dir().resolve(),
        _fallback_reports_dir("Documents").resolve(),
    )


def _openable_pdf(path) -> Path | None:
    """``path`` as a PDF this app saved, or None: the guard in front of
    handing a file to another program. Only a .pdf that exists, resolved
    (links and '..' followed) inside a saved-documents folder — anything
    else there (an export named by the page, an attachment) could be run
    rather than shown by the program the system picks."""
    try:
        target = Path(str(path or "")).resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    if target.suffix.lower() != ".pdf" or not target.is_file():
        return None
    if target not in _SAVED_AS and not any(
        target.is_relative_to(root) for root in _saved_document_roots()
    ):
        return None
    return target


def _open_with_default_app(target: Path) -> None:
    """Hand a file to the program the system opens that kind of file with."""
    if sys.platform == "win32":
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])


def _default_pdf_app(pdf: Path) -> str | None:
    """The name of the program the system opens a PDF with ("Preview",
    "Microsoft Edge"), for the viewer's button; None when it can't be told,
    and the button says "your PDF app"."""
    try:
        if sys.platform == "darwin":
            # pyobjc, which pywebview's macOS backend brings along
            from AppKit import NSWorkspace
            from Foundation import NSURL

            app = NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(
                NSURL.fileURLWithPath_(str(pdf))
            )
            if app is None:
                return None
            return Path(str(app.path())).stem or None
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            size = wintypes.DWORD(260)
            buf = ctypes.create_unicode_buffer(size.value)
            # ASSOCF_NONE, ASSOCSTR_FRIENDLYAPPNAME
            found = ctypes.windll.shlwapi.AssocQueryStringW(
                0, 4, ".pdf", None, buf, ctypes.byref(size)
            )
            return (buf.value or None) if found == 0 else None
    except Exception:
        return None
    return None


def _reveal(path) -> dict:
    """Open the folder that holds a file this app saved (Explorer / Finder /
    the desktop's file manager), with the file selected where the system
    can. Only paths under the app's saved-documents folders and the user's
    Downloads folder, and files a Save As wrote, are accepted."""
    try:
        target = Path(str(path or "")).resolve()
        allowed = (*_saved_document_roots(), (Path.home() / "Downloads").resolve())
        if target not in _SAVED_AS and not any(
            target.is_relative_to(base) for base in allowed
        ):
            return {"success": False, "error": "Not a file this app saved"}
        folder = target if target.is_dir() else target.parent
        if sys.platform == "win32":
            if target.is_file():
                subprocess.Popen(["explorer", "/select,", str(target)])
            else:
                os.startfile(str(folder))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            args = (
                ["open", "-R", str(target)]
                if target.is_file()
                else ["open", str(folder)]
            )
            subprocess.Popen(args)
        else:
            subprocess.Popen(["xdg-open", str(folder)])
    except Exception as exc:
        return {"success": False, "error": str(exc)}
    return {"success": True}


# The page a Save PDF window shows: the PDF under a toolbar. The platform
# viewers offered no Save or Print on macOS, and Cmd+S did nothing (F24);
# the program the system opens a PDF with has both, so the toolbar opens
# the file there, or shows it in its folder. Cmd/Ctrl+P and Cmd/Ctrl+S do
# the first.
_VIEWER_PAGE = Template("""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>$title</title>
<style>
  :root { color-scheme: light dark; }
  html, body { margin: 0; height: 100%; }
  body { display: flex; flex-direction: column; background: #525659;
         font: 13px -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  .bar { display: flex; align-items: center; gap: 8px; padding: 6px 10px;
         background: #f3f4f6; color: #1f2937; border-bottom: 1px solid #c9ced6; }
  .name { font-weight: 600; white-space: nowrap; }
  /* where the file was saved: #6b7280 was 4.39:1 on the light bar */
  .where { flex: 1; min-width: 0; color: #686f7d; white-space: nowrap;
           overflow: hidden; text-overflow: ellipsis; }
  .note { color: #b91c1c; }
  button { font: inherit; padding: 4px 10px; border: 1px solid #9aa3af;
           border-radius: 4px; background: #fff; color: inherit; cursor: pointer; }
  button:disabled { opacity: .5; cursor: default; }
  iframe { flex: 1; width: 100%; border: 0; background: #fff; }
  @media (prefers-color-scheme: dark) {
    .bar { background: #1f2937; color: #e5e7eb; border-color: #374151; }
    .where { color: #9ca3af; }
    .note { color: #fca5a5; }
    button { background: #374151; border-color: #4b5563; }
  }
</style>
</head>
<body>
<div class="bar" role="toolbar" aria-label="$name">
  <span class="name">$name</span>
  <span class="where" title="$path">Saved in $where</span>
  <span class="note" id="note" role="status"></span>
  <button type="button" id="open-in-app" disabled
          title="Print it, or save a copy somewhere else, from there">$open_label</button>
  <button type="button" id="show-in-folder" disabled>Show in folder</button>
</div>
<iframe src="$src" title="$name"></iframe>
<script>
(function () {
  var note = document.getElementById('note');
  function call(name) {
    var api = window.pywebview && window.pywebview.api;
    if (!api || !api[name]) { note.textContent = 'Not available in this window.'; return; }
    note.textContent = '';
    api[name]().then(function (r) {
      if (!r || !r.success) note.textContent = (r && r.error) || 'That did not work.';
    });
  }
  function ready() {
    document.getElementById('open-in-app').disabled = false;
    document.getElementById('show-in-folder').disabled = false;
  }
  document.getElementById('open-in-app').addEventListener('click', function () {
    call('open_in_default_app');
  });
  document.getElementById('show-in-folder').addEventListener('click', function () {
    call('show_in_folder');
  });
  document.addEventListener('keydown', function (e) {
    if ((e.metaKey || e.ctrlKey) && (e.key === 'p' || e.key === 's')) {
      e.preventDefault();
      call('open_in_default_app');
    }
  });
  if (window.pywebview && window.pywebview.api && window.pywebview.api.open_in_default_app) ready();
  else window.addEventListener('pywebviewready', ready);
})();
</script>
</body>
</html>
""")


def _write_viewer(pdf: Path, title: str) -> Path:
    """Write the viewer page for a saved PDF and return it. It goes in the
    app's own data folder, never beside the user's files; pages older than
    a day are cleared out as a new one is written."""
    folder = get_data_dir() / "viewer"
    folder.mkdir(parents=True, exist_ok=True)
    cutoff = time.time() - 86400
    for old in folder.glob("viewer-*.html"):
        try:
            if old.stat().st_mtime < cutoff:
                old.unlink()
        except OSError:
            pass
    app = _default_pdf_app(pdf)
    page = _VIEWER_PAGE.substitute(
        title=_html_escape(title or pdf.name),
        name=_html_escape(pdf.name),
        path=_html_escape(str(pdf)),
        where=_html_escape(str(pdf.parent)),
        src=_html_escape(pdf.as_uri()),
        open_label=_html_escape(f"Open in {app}" if app else "Open in your PDF app"),
    )
    dest = folder / f"viewer-{secrets.token_hex(8)}.html"
    dest.write_text(page, encoding="utf-8")
    return dest


class DocumentViewerApi:
    """js_api of a Save PDF window: its toolbar's two buttons. Bound to the
    one file the window shows — no method takes a path, so the page can't
    name another file — with the path guard behind that. State stays
    underscore-private (see PickerApi)."""

    def __init__(self, path):
        self._path = str(path)

    def open_in_default_app(self) -> dict:
        target = _openable_pdf(self._path)
        if target is None:
            return {
                "success": False,
                "error": "This PDF has been moved or deleted. Use Show in folder.",
            }
        try:
            _open_with_default_app(target)
        except Exception as exc:
            return {"success": False, "error": str(exc)}
        return {"success": True}

    def show_in_folder(self) -> dict:
        return _reveal(self._path)


# The window's title (W-206): the product's name on the picker, and
# "<company> — <product name>" while a company is open, as the page's
# own document.title reads (app.js showCompany). WebView2 and macOS's
# WebKit window never take a page's title, so the page hands the company's
# name over (set_window_title) and the picker puts the plain one back.
# Nothing finds the window by its title: a second launch is caught by the
# port (_server_already_running), the gate's tools find it by its process
# (Windows) or owner name (macOS), and DevTools targets by the page's title.
WINDOW_TITLE = PRODUCT_NAME


# Switch company and an AI assistant's call (#1401): how long the switch
# waits for the calls running in the company being closed to answer, and
# what the company list says meanwhile and when the wait ran out.
SWITCH_HOLD_SECONDS = 30.0
# How long closing the window waits for a switch already stopping the server
# (stop_server's own 10 s and the kill after it).
SWITCH_STOP_JOIN = 30.0
SWITCH_WAITING = (
    "Waiting for the AI assistant to finish a request in the company you left…"
)
SWITCH_CUT_OFF = (
    "The AI assistant's request did not finish within "
    f"{SWITCH_HOLD_SECONDS:.0f} seconds, so the company was closed anyway. "
    "Check that its last change was made only once."
)


def _mac_view(window):
    """pywebview's own Mac view of this window, or None."""
    from webview.platforms import cocoa

    return cocoa.BrowserView.instances.get(window.uid)


def _window_cookies(window) -> list:
    """The window's cookies, for the launcher's own question of its server.

    On a Mac, pywebview 6.2.1 reads its view's ``url`` inside WebKit's
    callback to choose the cookies of the page's host, and sets that
    attribute only in ``load_url()``. A window whose page was reached by a
    link (the firm's sign-in is) has none, and the AttributeError raised in
    the callback ended the app (2.35.0-rc.1 round 2, the Mac's lap). The
    view is given the page's address first; when it cannot be given one, no
    cookie is read and the caller answers as for nobody signed in."""
    if sys.platform == "darwin":
        view = _mac_view(window)
        if view is None:
            return []
        address = window.get_current_url()
        view.url = address if isinstance(address, str) else ""
    return window.get_cookies() or []


def window_title_for(company: str = "") -> str:
    """The title for a company's name: control characters out, the name cut
    to 100 characters; the plain product name for none."""
    name = re.sub(r"[\x00-\x1f\x7f]+", " ", str(company or "")).strip()[:100].strip()
    return f"{name} — {WINDOW_TITLE}" if name else WINDOW_TITLE


# ---------------------------------------------------------------------------
# Serve this office from this computer (#1961, stage 4)
#
# The window's process is the one that asks Windows: it is in the person's
# own session, where the permission prompt can show. What is decided, what
# is asked and what each ending means are in app/services/office_serving.py;
# the calls into Windows are in app/services/windows_elevation.py. Here is
# only what the launcher knows (which copy is running, which server answers
# on the port) and the page a serving computer's window opens on.
# ---------------------------------------------------------------------------


def _office_probe(port: int) -> str:
    """What answers on this computer's port: "served" (a copy that serves
    the office says so in /health), "other" (some SlowBooks Pro server, the
    window's own included) or "none"."""
    try:
        # this computer only, never through a proxy the environment names
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{int(port)}/health", timeout=2) as resp:
            body = json.loads(resp.read(4096).decode("utf-8") or "{}")
    except (OSError, ValueError):
        return "none"
    if isinstance(body, dict) and body.get("served") is True:
        return "served"
    return "other"


def _this_computer():
    """The copy that is running, for office_serving's checks."""
    from app.services import office_serving

    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return office_serving.Computer(
        platform=sys.platform,
        installed=FROZEN and _is_installed_copy(),
        exe=Path(os.path.realpath(sys.executable)),
        data_dir=get_data_dir(),
        default_data_dir=Path(local) / "SlowBooksPro" / "data",
        process_id=os.getpid(),
    )


def _windows_seam():
    from app.services.windows_elevation import Windows

    return Windows()


def _office_addresses() -> list[str]:
    """What the office types in a browser: this computer's name, then its
    address on the network."""
    from app.services import office_serving

    found = _lan_addresses()
    name = found[0] if found and not found[0][:1].isdigit() else ""
    ips = [a for a in found if a[:1].isdigit()]
    return office_serving.addresses(name, ips)


def _serves_the_office() -> bool:
    """This computer is serving the office now (Windows only: nowhere else
    does the app set that up)."""
    if sys.platform != "win32":
        return False
    from app.services import office_serving

    return _office_probe(office_serving.SERVE_PORT) == "served"


# The look of the launcher's two pages about serving the office.
_OFFICE_PAGE_STYLE = """<style>
  body { font-family: "Segoe UI", system-ui, sans-serif; background: #f4f6f8;
         margin: 0; display: flex; justify-content: center; color: #1a2b3c; }
  .wrap { max-width: 520px; width: 100%; padding: 40px 24px; }
  h1 { font-size: 22px; margin: 0 0 4px; }
  .sub { color: #556; font-size: 14px; margin-bottom: 20px; }
  .card { background: #fff; border: 1px solid #d8dee4; border-radius: 8px;
          padding: 16px; margin-bottom: 14px; font-size: 14px; line-height: 1.5; }
  .card h2 { font-size: 15px; margin: 0 0 6px; }
  .card ul { margin: 6px 0 10px 18px; padding: 0; }
  .card li { margin-bottom: 4px; }
  code { font-size: 14px; user-select: all; }
  button { padding: 9px 14px; border: 0; border-radius: 6px; font-size: 14px;
           font-weight: 600; cursor: pointer; }
  button.primary { background: #2f6fed; color: #fff; }
  button.plain { background: #e8ecf1; color: #1a2b3c; border: 1px solid #c6ccd4; }
  button.danger { background: #b3261e; color: #fff; }
  button:disabled { opacity: .6; cursor: default; }
  button:focus-visible { outline: 2px solid #a37a29; outline-offset: 2px; }
  #said { margin-top: 10px; }
  [hidden] { display: none !important; }
</style>"""

# What the window opens on when this computer serves the office: the books
# in use are the server's, not this account's own copies, so the company
# list is not shown. Two things to do: open the served copy in the browser,
# or stop serving.
OFFICE_HOST_HTML = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>@PRODUCT_NAME@</title>
@STYLE@
</head>
<body>
<main class="wrap">
  <h1>@PRODUCT_NAME@</h1>
  <div class="sub" id="lead">This computer serves the office.</div>

  <section class="card" id="open-card" aria-labelledby="open-h">
    <h2 id="open-h">Work in the books</h2>
    <div>On this computer, SlowBooks Pro is in your browser at <code id="local"></code>.
      The office opens it from other computers at:</div>
    <ul id="addresses"></ul>
    <button type="button" class="primary" id="open-btn">Open SlowBooks Pro in my browser</button>
  </section>

  <section class="card" id="stop-card" aria-labelledby="stop-h">
    <h2 id="stop-h">Stop serving the office</h2>
    <ul id="stop-what"></ul>
    <div id="stop-ask">
      <button type="button" class="plain" id="stop-btn">Stop serving the office&hellip;</button>
    </div>
    <div id="stop-sure" hidden>
      <div><strong>Stop serving the office from this computer?</strong> Everyone else should be out of the books first.</div>
      <div style="margin-top:10px;">
        <button type="button" class="plain" id="stop-no">Cancel</button>
        <button type="button" class="danger" id="stop-yes">Stop serving the office</button>
      </div>
    </div>
    <div id="said" role="status" aria-live="polite"></div>
    <div id="after" hidden style="margin-top:10px;">
      <button type="button" class="primary" id="list-btn">Open the company list</button>
    </div>
  </section>
</main>
<script>
function put(id, text) { document.getElementById(id).textContent = text; }
function items(id, lines) {
  const ul = document.getElementById(id);
  ul.textContent = '';
  (lines || []).forEach(function (line) {
    const li = document.createElement('li');
    li.textContent = line;
    ul.appendChild(li);
  });
}
async function fill() {
  const st = await window.pywebview.api.office_serving_state();
  put('local', st.local_address);
  items('addresses', st.addresses);
  items('stop-what', st.what_stopping_does);
}
document.getElementById('open-btn').onclick = async function () {
  const out = await window.pywebview.api.open_served_office();
  if (out && out.success === false) put('said', out.error || '');
};
document.getElementById('stop-btn').onclick = function () {
  document.getElementById('stop-ask').hidden = true;
  document.getElementById('stop-sure').hidden = false;
  document.getElementById('stop-no').focus();
};
document.getElementById('stop-no').onclick = function () {
  document.getElementById('stop-sure').hidden = true;
  document.getElementById('stop-ask').hidden = false;
  document.getElementById('stop-btn').focus();
};
document.getElementById('stop-yes').onclick = async function () {
  const yes = document.getElementById('stop-yes'), no = document.getElementById('stop-no');
  yes.disabled = true; no.disabled = true;
  put('said', 'Waiting for Windows\\u2026');
  let out;
  try {
    out = await window.pywebview.api.stop_serving_office();
  } catch (e) {
    out = { state: 'failed', message: 'SlowBooks Pro did not get an answer. Nothing more was done.', notes: [] };
  }
  yes.disabled = false; no.disabled = false;
  put('said', [out.message].concat(out.notes || []).join(' '));
  if (out.state === 'stopped') {
    put('lead', out.message);
    document.getElementById('open-card').hidden = true;
    document.getElementById('stop-sure').hidden = true;
    document.getElementById('stop-what').hidden = true;
    put('said', [out.message].concat(out.notes || []).concat([out.copies_note || '']).join(' '));
    if (out.after_label) document.getElementById('list-btn').textContent = out.after_label;
    document.getElementById('after').hidden = false;
    document.getElementById('list-btn').focus();
  } else {
    document.getElementById('stop-sure').hidden = true;
    document.getElementById('stop-ask').hidden = false;
  }
};
document.getElementById('list-btn').onclick = function () {
  window.pywebview.api.show_picker();
};
if (window.pywebview && window.pywebview.api) fill();
else window.addEventListener('pywebviewready', fill);
</script>
</body>
</html>
""".replace("@STYLE@", _OFFICE_PAGE_STYLE).replace(
    "@PRODUCT_NAME@", _html_escape(PRODUCT_NAME)
)


def _first_page_kind() -> str:
    """Which page the window opens on: the served office's, the one that
    says the served books are not answering yet, or the company list
    (office_serving.first_page decides)."""
    from app.services import office_serving

    if sys.platform != "win32":
        return office_serving.PAGE_COMPANIES
    return office_serving.first_page(
        sys.platform,
        _office_probe(office_serving.SERVE_PORT),
        office_serving.marked_as_serving(get_data_dir()),
    )


# What the window opens on when this computer is marked as serving the
# office and the served books do not answer (the server may still be
# starting after a restart). The company list is not shown and nothing is
# opened by itself: this account's own copies are as they were the day
# serving started, and work entered in them is not in the office's books.
OFFICE_WAITING_HTML = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>@PRODUCT_NAME@</title>
@STYLE@
</head>
<body>
<main class="wrap">
  <h1>@PRODUCT_NAME@</h1>
  <div class="sub">This computer serves the office&rsquo;s books.</div>

  <section class="card" aria-labelledby="wait-h">
    <h2 id="wait-h">The office&rsquo;s books are not answering yet</h2>
    <div>This computer serves the office&rsquo;s books. They are not answering yet.
      They may still be starting after a restart. Wait a minute, then try again.</div>
    <div style="margin-top:10px;">
      <button type="button" class="primary" id="again-btn">Try again</button>
    </div>
    <div id="said" role="status" aria-live="polite"></div>
  </section>

  <section class="card" aria-labelledby="copies-h">
    <h2 id="copies-h">The copies on this computer</h2>
    <div>This computer also has your own copies of the books, <span id="as-of">as they were when serving started</span>.
      They are not the office&rsquo;s books: nothing entered since then is in them,
      and nothing you enter in them reaches the office.</div>
    <div style="margin-top:10px;">
      <button type="button" class="plain" id="copies-btn">Open the copies on this computer as they were when serving started</button>
    </div>
  </section>
</main>
<script>
function put(id, text) { document.getElementById(id).textContent = text; }
async function fill() {
  const st = await window.pywebview.api.office_waiting_state();
  if (st && st.served_since) {
    put('as-of', 'as they were on ' + st.served_since);
    put('copies-btn', 'Open the copies on this computer as they were on ' + st.served_since);
  }
  document.getElementById('again-btn').focus();
}
document.getElementById('again-btn').onclick = async function () {
  const btn = document.getElementById('again-btn');
  btn.disabled = true;
  put('said', 'Asking\\u2026');
  let out;
  try {
    out = await window.pywebview.api.office_try_again();
  } catch (e) {
    out = { served: false };
  }
  if (out && out.served) return;  // the office's page is on its way
  btn.disabled = false;
  put('said', 'Still no answer. If this computer was just restarted, give it another minute.');
};
document.getElementById('copies-btn').onclick = function () {
  window.pywebview.api.open_own_copies();
};
if (window.pywebview && window.pywebview.api) fill();
else window.addEventListener('pywebviewready', fill);
</script>
</body>
</html>
""".replace("@STYLE@", _OFFICE_PAGE_STYLE).replace(
    "@PRODUCT_NAME@", _html_escape(PRODUCT_NAME)
)


# A firm's install (#1961): only a firm administrator adds a company, and the
# company list is shown before anyone has signed in. So the list makes none:
# a company is added from inside one, by a firm administrator who has signed
# in (Companies, + New Company). The list still makes the first company of an
# install that has none to open, or nobody could ever sign in.
FIRM_NEEDS_NO_COMPANY = (
    "This install already has a company. To set up a firm profile, open the "
    "company, sign in as an administrator and choose Settings, then Users "
    "and security."
)
FIRM_CLOSE_FIRST = "Close the company that is open first."
FIRM_ADMIN_AT_WINDOW = (
    "Sign in as a firm administrator in this window first, then try again."
)
FIRM_OPENS_AT_SIGN_IN = (
    "This install has a firm profile: the companies are opened after "
    "signing in to the firm."
)

FIRM_ADDS_COMPANIES = (
    "On a firm's install a firm administrator adds a company: open a "
    "company, sign in, and choose Companies, then + New Company."
)


def _firm_adds_companies(companies) -> bool:
    """Whether this install has a firm profile and a company to open. A
    firm profile that cannot be read still counts as one."""
    if not any(not c.get("missing") for c in companies or []):
        return False
    from app.services import firm_store

    try:
        return firm_store.load(assume_supported=True) is not None
    except firm_store.FirmError:
        return True
    except Exception:
        return False


class PickerApi:
    """js_api bridge, available as window.pywebview.api on both the company
    picker AND the main app window (the same Window object is reused --
    the picker's own JS navigates it to the running app on success).

    IMPORTANT: all state on this object MUST be underscore-private.
    pywebview recursively serializes every PUBLIC attribute of the js_api
    object to expose it to JavaScript -- storing the pywebview Window here
    as `self.window` sent that walk into the native WinForms object graph,
    producing endless console spam ('AccessibilityObject.Bounds.Empty...
    maximum recursion depth exceeded', 'CoreWebView2 can only be accessed
    from the UI thread') on every page load. Underscore names are skipped
    by pywebview's get_functions(), so only the methods below are exposed.
    """

    def __init__(self, port: int, log_fh=None):
        self._port = port
        self._server: subprocess.Popen | None = None
        self._window = None  # set by run_window once the window exists
        # First load of the picker opens the last company straight to
        # sign-in (owner, 2026-09-13: "when there are companies it loads to
        # companies now"); a picker reached by choice — sign out, Switch
        # company — must not, or you could never leave.
        self._auto_open = True
        self._log_fh = log_fh
        self._startup_status = ""  # the server's start-up note (#693)
        # This run's window secret (#719): the server child has it, the
        # page never does; reset_admin_password sends it for the page.
        self._window_secret = secrets.token_urlsafe(32)
        # the recovery key the open company was unlocked with, if it was
        self._recovery_key = ""
        # the backup file chosen on the first screen, kept while its
        # recovery key is asked for (#1312); never a path the page sends
        self._backup_choice: str | None = None
        # Switch company waiting on an AI assistant's call (#1401): the
        # server being closed, set while the wait runs, and what the
        # picker says about it. Exactly one of the switch and the window's
        # close stops it: whichever claims it first (_closing_stopper,
        # under _own_lock); the switch's thread, for the close to wait on.
        self._own_lock = threading.Lock()
        self._closing_server: subprocess.Popen | None = None
        self._closing_stopper = ""
        self._closing_thread: threading.Thread | None = None
        self._closing_text = ""
        # Serve this office from this computer (#1961): one at a time, and
        # a ticket from the server is taken once.
        self._office_lock = threading.Lock()
        self._office_tickets: set[str] = set()
        # the window on a firm's install (#1961): one start at a time
        self._firm_lock = threading.Lock()

    # ----- the window on a firm's install (#1961) ---------------------------

    def _firm_url(self) -> str:
        return f"http://127.0.0.1:{self._port}"

    def open_firm(self) -> dict:
        """Start the server the firm's way and hand back its address: the
        firm's sign-in page, which names no company. For an install with a
        firm profile, and for a new one with no company yet whose person
        answered "Many clients" (the firm profile is made on that page).
        An install of one business, with companies and no firm profile, is
        refused: it sets a firm profile up under Settings."""
        from app.services import company_service

        with self._firm_lock:
            server = self._server
            if _FIRM_WINDOW.get("on") and server is not None and server.poll() is None:
                return {"success": True, "url": self._firm_url()}
            if not install_has_firm():
                try:
                    listed = company_service.manifest_list_companies()
                except Exception:
                    listed = [{}]
                if listed:
                    return {"success": False, "error": FIRM_NEEDS_NO_COMPANY}
            if server is not None and server.poll() is None:
                return {"success": False, "error": FIRM_CLOSE_FIRST}
            self._prepare_server()
            try:
                self._server = launch_firm(
                    self._port,
                    output=self._log_fh,
                    on_progress=self._set_startup_status,
                )
            except Exception as exc:
                return {"success": False, "error": str(exc)}
            return {"success": True, "url": self._firm_url()}

    def _firm_serving(self) -> bool:
        server = self._server
        return bool(
            _FIRM_WINDOW.get("on") and server is not None and server.poll() is None
        )

    def _firm_admin_signed_in(self) -> bool:
        """Whether the person at this window is signed in as a firm
        administrator, asked of the window's own server with the window's
        own cookies (read by the launcher, never taken from the page) and
        this run's secret. Anything short of a plain yes is a no."""
        from app.services import desktop_window

        window = self._window
        if window is None or not self._firm_serving():
            return False
        try:
            jar = _window_cookies(window)
        except Exception:
            return False
        pairs = []
        for cookie in jar:
            try:
                for name, morsel in cookie.items():
                    pairs.append(f"{name}={morsel.value}")
            except Exception:
                continue
        if not pairs:
            return False
        request = urllib.request.Request(
            self._firm_url() + "/api/auth/status",
            headers={
                "Cookie": "; ".join(pairs),
                desktop_window.SECRET_HEADER: self._window_secret,
            },
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=15) as resp:
                out = json.loads(resp.read().decode("utf-8") or "{}")
        except (OSError, ValueError):
            return False
        firm = out.get("firm") if isinstance(out, dict) else None
        if not isinstance(firm, dict) or firm.get("admin") is not True:
            return False
        if out.get("authenticated") is True:
            return firm.get("staff") is True
        return firm.get("signed_in") is True and not firm.get("must_change_password")

    def _restart_firm(self) -> dict:
        """Stop the firm's server and start it again (a company was added to
        the list from a backup, or unlocked): the same address, and the
        person's sign-in is kept by the page's own cookie."""
        with self._firm_lock:
            with self._own_lock:
                proc, self._server = self._server, None
            self._hold_assistant(proc, SWITCH_HOLD_SECONDS)
            stop_server(proc)
            self._prepare_server()
            try:
                self._server = launch_firm(
                    self._port,
                    output=self._log_fh,
                    on_progress=self._set_startup_status,
                )
            except Exception as exc:
                return {"success": False, "error": str(exc)}
        return {"success": True, "url": self._firm_url()}

    def firm_unlock_company(
        self,
        filename: str,
        username: str = "",
        password: str = "",
        recovery_key: str = "",
    ) -> dict:
        """A company encrypted under a key of its own (#290), unlocked by a
        firm administrator who is signed in at this window, with one of
        that company's administrators' sign-ins or its recovery key. The
        key is kept in this launcher's memory until the app closes, and the
        firm's server is started again with it."""
        from app.services import company_keyring, company_service

        if not self._firm_admin_signed_in():
            return {"success": False, "error": FIRM_ADMIN_AT_WINDOW}
        safe = company_service.safe_company_filename(str(filename or ""))
        db_path = company_service.company_db_path(safe) if safe else None
        if db_path is None or not db_path.exists():
            return {"success": False, "error": "That company file is not here."}
        try:
            key = company_keyring.unlock(
                db_path, username=username, password=password, recovery_key=recovery_key
            )
        except company_keyring.Locked as exc:
            return {"success": False, "locked": True, "error": str(exc)}
        _FIRM_WINDOW["keys"][safe] = key
        return self._restart_firm()

    def firm_locked_companies(self) -> dict:
        """The companies on the list that are encrypted under a key of their
        own and not unlocked in this run, with their administrators'
        usernames, for a firm administrator signed in at this window."""
        from app.services import company_file, company_keyring, company_service

        if not self._firm_admin_signed_in():
            return {"success": False, "error": FIRM_ADMIN_AT_WINDOW}
        rows = []
        for entry in company_service.manifest_list_companies():
            name = entry.get("file") or ""
            path = company_service.company_db_path(name)
            if path is None or entry.get("missing"):
                continue
            if name in _FIRM_WINDOW["keys"] or not company_file.is_encrypted_file(path):
                continue
            if not company_keyring.exists(path):
                continue
            rows.append(
                {
                    "file": name,
                    "name": entry.get("name") or name,
                    "admins": company_keyring.admins(company_keyring.load(path)),
                }
            )
        return {"success": True, "companies": rows}

    def firm_missing_companies(self) -> dict:
        """The list's entries whose company file is missing (#1054), for a
        firm administrator signed in at this window."""
        from app.services import company_service

        if not self._firm_admin_signed_in():
            return {"success": False, "error": FIRM_ADMIN_AT_WINDOW}
        return {
            "success": True,
            "companies": [
                {"file": c.get("file") or "", "name": c.get("name") or ""}
                for c in company_service.manifest_list_companies()
                if c.get("missing")
            ],
        }

    def firm_remove_from_list(self, filename: str) -> dict:
        """remove_from_list for a firm administrator signed in at this
        window: the list's entry of a company whose file is missing."""
        from app.services import company_service

        if not self._firm_admin_signed_in():
            return {"success": False, "error": FIRM_ADMIN_AT_WINDOW}
        try:
            return company_service.remove_missing_from_list(str(filename or ""))
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def firm_open_backup(self, recovery_key: str = "") -> dict:
        """Open a backup as a company (#1312) on a firm's install, for a
        firm administrator signed in at this window. The backup is added to
        the list as a company of its own, and the firm's server is started
        again so it is served. A backup of a company that was in this firm
        carries the firm's mark and its people, so it comes back in the
        firm; any other is outside it until it is brought in (Settings,
        Firm, the firm's companies)."""
        if not self._firm_admin_signed_in():
            return {"success": False, "error": FIRM_ADMIN_AT_WINDOW}
        key = (recovery_key or "").strip()
        path = self._backup_choice if key else None
        if not path:
            try:
                path = self._choose_backup_file()
            except Exception as exc:
                return {
                    "success": False,
                    "error": f"Could not open the file dialog: {exc}",
                }
        if not path:
            return {"success": False, "cancelled": True}
        self._backup_choice = path
        from app.services import backup_files

        out = backup_files.add_company_from_backup(path, key)
        if not out.get("success"):
            asks = out.get("code") in ("needs_key", "wrong_recovery_key")
            if not asks:
                self._backup_choice = None
            return {
                "success": False,
                "error": out.get("error") or "Could not open the backup.",
                "code": out.get("code"),
                "needs_key": asks,
            }
        self._backup_choice = None
        if out.get("key") is not None:
            # an encrypted backup keeps a key of its own: unlocked for
            # this run by the recovery key just typed
            _FIRM_WINDOW["keys"][out["file"]] = out["key"]
        again = self._restart_firm()
        if not again.get("success"):
            return {
                "success": False,
                "added": True,
                "error": f"{out['name']} was added, but SlowBooks Pro could not "
                f"start again: {again.get('error')}",
            }
        return {
            "success": True,
            "url": again["url"],
            "name": out["name"],
            "file": out["file"],
        }

    def _prepare_server(self, recovery_key: str = "") -> None:
        """What the next server child is told about the window (#719)."""
        # the company being closed has stopped first: its server holds the
        # port (#1401; SWITCH_HOLD_SECONDS and stop_server bound the wait)
        closing = self._closing_server
        if closing is not None:
            try:
                closing.wait(timeout=SWITCH_HOLD_SECONDS + 30)
            except subprocess.TimeoutExpired:
                pass
        self._closing_text = ""
        self._recovery_key = recovery_key
        _WINDOW_ENV.clear()
        _WINDOW_ENV.update(
            {"secret": self._window_secret, "recovery": bool(recovery_key)}
        )

    def open_document_html(self, title: str, html: str) -> dict:
        """Show already-fetched, already-authenticated HTML (an invoice/
        estimate print-preview page) in a new native window.

        Since #823 a print sheet opens at a one-time address instead
        (open_document_url); this is the page's fallback when that address
        cannot be made. A window given html= has no address, so its print
        footer carries a data: string.

        Why the caller fetches the content itself rather than handing over
        a URL for a fresh window to load: a fresh pywebview window is a
        SEPARATE top-level browsing context, and field testing showed it
        does NOT reliably carry the main window's session cookie (still
        got {"detail":"Not authenticated"} even though windows in this
        process nominally share one WebView2 profile). desktop_shim.js
        instead fetches the URL from the already-authenticated page's own
        JavaScript -- exactly like the app's normal API calls, which is
        why those always work -- and hands the finished content over here
        to display. No further authenticated network request is needed.

        An <iframe> overlay was tried before this and rejected outright:
        the app sends Content-Security-Policy: frame-ancestors 'none'
        (deliberate anti-clickjacking), so framing renders "This content
        is blocked" even same-origin, even from the app itself. A new
        top-level window sidesteps that; it isn't a frame.
        """
        try:
            import webview

            webview.create_window(
                title or PRODUCT_NAME,
                html=html,
                zoomable=True,
                text_select=True,
            )
        except Exception as exc:
            return {"success": False, "error": str(exc)}
        return {"success": True}

    def open_document_url(self, title: str, url: str) -> dict:
        """Open a print sheet at its one-time address (#823) in a new native
        window: http://127.0.0.1:<this port>/print/<token>, which the page
        got from POST /api/print-tokens under its own sign-in.

        open_document_html's window has no address, so the print dialog's
        footer printed the window's data: URL, a long base64 string, along
        the bottom of every page (2.31.7 gate, W-123). This window has a
        real one, short and on localhost, and needs no cookie: the token is
        the permission, for a minute and one open. Relative links and
        assets in the sheet resolve against the server as in a browser.
        Only this server's /print/ addresses are opened here."""
        prefix = f"http://127.0.0.1:{self._port}/print/"
        token = str(url or "")[len(prefix) :]
        if not str(url or "").startswith(prefix) or not re.fullmatch(
            r"[A-Za-z0-9_-]{16,128}", token
        ):
            return {
                "success": False,
                "error": "Only a print page of this SlowBooks Pro can be opened here",
            }
        try:
            import webview

            webview.create_window(
                title or PRODUCT_NAME, url, zoomable=True, text_select=True
            )
        except Exception as exc:
            return {"success": False, "error": str(exc)}
        return {"success": True}

    def print_document_pdf(self, title: str, base64_data: str) -> dict:
        """Print a document's PDF, fetched and base64-encoded by the page,
        through the Mac's print panel (#1030, 2.32.0 gate NEW-255).

        On a Mac a document's Print prints its saved PDF, not the sheet:
        WebKit ignores ``break-before: avoid`` and ``break-inside: avoid``,
        so an invoice whose last rows ended near a sheet's foot printed one
        more sheet carrying only its footer, or nothing, with no rule that
        could stop it; the PDF, drawn by WeasyPrint, keeps the footer with
        the block before it. The panel is the same one the sheet's print
        opened, with orientation, paper size and scale (NEW-209). On Windows
        and Linux the sheet prints itself as before (Chromium honours the
        rules), and this answers ``unsupported`` so the page goes on to it."""
        if sys.platform != "darwin":
            return {
                "success": False,
                "unsupported": True,
                "error": "The page prints itself on this system",
            }
        import base64

        try:
            data = base64.b64decode(base64_data)
        except Exception as exc:
            return {"success": False, "error": str(exc)}
        if data[:5] != b"%PDF-":
            return {"success": False, "error": "That is not a PDF"}
        try:
            mac_print_pdf(data, str(title or ""))
        except Exception as exc:
            return {"success": False, "error": str(exc)}
        return {"success": True}

    def open_external(self, url: str) -> dict:
        """Open a URL in the user's default browser (employee portal links —
        a separate cookie-based site that must NOT be rendered in a
        document window, where its own links have no origin to resolve
        against), or a mailto: link in their mail program (Contact
        support's Send, which WKWebView drops on its own: 2.30.0 gate
        NEW-185). http(s) and mailto only."""
        try:
            import webbrowser

            if not re.match(r"^(https?://|mailto:)", str(url or ""), re.IGNORECASE):
                return {
                    "success": False,
                    "error": "Only http(s) and mailto links can be opened",
                }
            webbrowser.open(str(url))
        except Exception as exc:
            return {"success": False, "error": str(exc)}
        return {"success": True}

    def open_document_pdf(
        self, title: str, base64_data: str, folder: str = "", save_as: bool = False
    ) -> dict:
        """Save an already-fetched PDF (base64-encoded by the caller) under
        Documents/SlowBooks Pro/Reports — or .../Documents for an invoice,
        estimate, statement or other document someone is sent — and show it
        in a new native window.
        The platform web view renders a file:// PDF with its own viewer
        (WebView2/Chromium on Windows, WKWebView on macOS, WebKitGTK on
        Linux), and a local file needs no authentication at all --
        sidestepping the same cross-window-cookie problem
        open_document_html's docstring describes.

        Field note (v2.9 lap): the file used to land in a temp folder, so
        "Save PDF" produced a window and nothing the user could find
        afterwards. Now it is a real file in a predictable place, never
        overwritten (a " (2)" suffix when the name is taken), and the path
        goes back to the page so it can say where. If the Documents folder
        refuses the write (macOS consent denied, Controlled Folder Access)
        the file goes to the app's data directory and ``note`` explains,
        so a denial never looks like a crash.

        The window shows the PDF under a toolbar (_VIEWER_PAGE): Open in
        <the PDF app>, which has Print and Save — the platform viewer had
        neither on macOS (F24) — and Show in folder.

        ``save_as`` (a report's Save As, #1693) asks where with the system's
        Save dialog instead; {"cancelled": True} when it is dismissed.
        """
        import base64

        try:
            import webview

            data = base64.b64decode(base64_data)
            # The title is the server's filename, "Invoice_1002.pdf": take
            # the extension off before the name is made safe, or the dot
            # became a dash and the file was "Invoice_1002-pdf.pdf" (F24).
            stem = re.sub(r"\.pdf$", "", str(title or ""), flags=re.IGNORECASE)
            name = _safe_temp_filename(stem, ".pdf")
            # an attachment says it is a document (the page knows); anything
            # else is sorted by the name the server gave it
            if save_as is True:
                dest, note = _save_as(self._window, name, data), None
                if dest is None:
                    return {"success": False, "cancelled": True}
            else:
                dest, note = _save_report(
                    name, data, _given_folder(folder) or _folder_for(name)
                )
            # The PDF under a toolbar (Open in the PDF app, Show in folder);
            # the bare PDF if the page can't be written.
            try:
                url, api = _write_viewer(dest, title).as_uri(), DocumentViewerApi(dest)
            except OSError:
                url, api = dest.as_uri(), None
            webview.create_window(
                title or PRODUCT_NAME,
                url,
                js_api=api,
                zoomable=True,
                text_select=True,
            )
        except Exception as exc:
            return {"success": False, "error": str(exc)}
        return _saved_result(dest, note)

    def save_document_file(
        self, title: str, base64_data: str, folder: str = "", save_as: bool = False
    ) -> dict:
        """Save an already-fetched export (a CSV, or anything the page would
        otherwise hand to a download link) under Documents/SlowBooks Pro/
        Reports, with the same fallback and "note" contract as
        open_document_pdf, and without opening a viewer. The shell prefers
        this over a blob <a download>: both WebView2 and WKWebView route a
        page-initiated download through native plumbing that the page
        cannot observe, so the user never learns whether or where the
        file landed. ``save_as`` as in open_document_pdf."""
        import base64

        try:
            data = base64.b64decode(base64_data)
            given = Path(str(title or ""))
            suffix = given.suffix if given.suffix else ".txt"
            name = _safe_temp_filename(given.stem, suffix)
            if save_as is True:
                dest, note = _save_as(self._window, name, data), None
                if dest is None:
                    return {"success": False, "cancelled": True}
            else:
                dest, note = _save_report(
                    name, data, _given_folder(folder) or "Reports"
                )
        except Exception as exc:
            return {"success": False, "error": str(exc)}
        return _saved_result(dest, note)

    def save_secret_file(self, name: str, text: str) -> dict:
        """Save a text the person must keep (the company file's recovery
        key, #290) where they choose, through a native Save panel. Not
        save_document_file: that lands in Documents/SlowBooks Pro/Reports
        with every export, which iCloud or OneDrive sync on many machines
        (2.24.0 gate: both agents saw the key go to a cloud folder).
        Returns {"success", "path"}, {"cancelled": True} when the panel is
        dismissed, or {"success": False, "error"}."""
        try:
            import webview

            window = self._window
            if window is None:
                return {"success": False, "error": "no window"}
            safe = _safe_temp_filename(
                Path(str(name or "recovery key.txt")).stem, ".txt"
            )
            chosen = window.create_file_dialog(
                webview.SAVE_DIALOG,
                directory=str(Path.home()),
                save_filename=safe,
            )
            if not chosen:
                return {"success": False, "cancelled": True}
            dest = Path(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)
            if not dest.suffix:
                dest = dest.with_suffix(".txt")
            dest.write_text(str(text or ""), encoding="utf-8")
            try:
                os.chmod(dest, 0o600)
            except OSError:
                pass
        except Exception as exc:
            return {"success": False, "error": str(exc)}
        return {"success": True, "path": str(dest)}

    def reveal_path(self, path: str) -> dict:
        """Open the folder that holds a file this app saved (Explorer /
        Finder / the desktop's file manager). Only paths under the app's
        own Reports and the user's Downloads folders are accepted."""
        return _reveal(path)

    def save_backup_file(self, filename: str) -> dict:
        """Copy a backup file straight from disk into the user's Downloads
        folder -- no HTTP request at all.

        Field test: fetching /api/backups/download/<file> from this page's
        own JS (the same pattern open_document_pdf/_html use) came back
        "Failed to fetch" even though the server logged a 200 for the exact
        same request. Root cause: that endpoint serves
        media_type="application/octet-stream" with Content-Disposition:
        attachment, and WebView2 (with ALLOW_DOWNLOADS on, needed elsewhere
        for the Save-As dialog on this same window) intercepts that at the
        network layer as a native download -- even when the request was
        made via fetch() from a page's own script, not a real click or
        navigation. The response never reaches the page's fetch() promise.
        A CSV export sidesteps this by switching to Content-Disposition:
        inline (browser-renderable text, so it's no longer download-
        flagged); an octet-stream binary has no such option. Since the
        desktop app and the backup file are on the same machine, this
        skips HTTP for the backup case entirely.
        """
        try:
            import shutil

            from app.services.backup_service import BACKUP_DIR, _safe_backup_filename

            safe_name = _safe_backup_filename(filename)
            if safe_name is None:
                return {"success": False, "error": "Invalid backup filename"}
            src = (BACKUP_DIR / safe_name).resolve()
            if not src.is_relative_to(BACKUP_DIR.resolve()) or not src.exists():
                return {"success": False, "error": "Backup file not found"}

            downloads = Path.home() / "Downloads"
            try:
                downloads.mkdir(parents=True, exist_ok=True)
                dest = downloads / src.name
                stem, suffix = src.stem, src.suffix
                n = 1
                while dest.exists():
                    dest = downloads / f"{stem} ({n}){suffix}"
                    n += 1
                shutil.copy2(src, dest)
            except PermissionError:
                # A refused folder is not a crash: say which folder, where
                # the backup already is, and how to allow it next time.
                return {
                    "success": False,
                    "error": (
                        f"SlowBooks Pro was not allowed to write to {downloads}. "
                        f"The backup is still at {src}. "
                        + _folder_permission_remedy(downloads)
                    ),
                }
        except Exception as exc:
            return {"success": False, "error": str(exc)}
        return {"success": True, "path": str(dest)}

    def _set_startup_status(self, text: str) -> None:
        self._startup_status = text

    def set_window_title(self, company: str = "") -> dict:
        """The open company's name in the window's title (W-206); "" puts
        the plain product name back."""
        title = window_title_for(company)
        try:
            if self._window is not None:
                self._window.set_title(title)
        except Exception:
            return {"success": False}
        return {"success": True, "title": title}

    def text_size(self) -> dict:
        """The Text size setting for the company picker (#813). The picker
        is the launcher's own page, with no origin, so it cannot read the
        size the company's pages keep in their storage; the pages hand it
        to the window (set_text_size) and the picker reads it here."""
        return {"size": load_text_size()}

    def set_text_size(self, size) -> dict:
        """Keep the Text size for the picker: text_size.js sends it from
        the company's pages, and the picker's own Ctrl + / Ctrl − send it
        too. Anything but one of the four sizes is refused."""
        return {"success": save_text_size(size)}

    def startup_status(self) -> dict:
        """What the server is doing while a company opens (#693): the
        picker shows it under the list while open_company is waiting."""
        return {"text": self._startup_status}

    def list_companies(self) -> dict:
        from app.services import company_service

        if install_has_firm():
            # A firm's install (#1961): nothing of any company is shown
            # before a sign-in, here as on a served install. The page opens
            # the firm's sign-in instead (open_firm).
            return {
                "companies": [],
                "last_opened": None,
                "auto_open": False,
                "firm_adds": "",
                "firm": True,
            }
        companies = company_service.manifest_list_companies()
        # Each company's own logo (2.32.0), for one that turned "Show the
        # company logo in SlowBooks Pro" on: read from its file as it lies,
        # never an encrypted one (locked until it is unlocked here).
        from app.services.company_logo import logo_data_uri_from_file

        for c in companies:
            path = (
                None
                if c.get("missing")
                else company_service.company_db_path(c.get("file") or "")
            )
            logo = logo_data_uri_from_file(path) if path is not None else ""
            if logo:
                c["logo"] = logo
        return {
            "companies": companies,
            "last_opened": company_service.get_last_opened(),
            "auto_open": self._auto_open,
            # a firm's install: the list offers no + Create New Company
            "firm_adds": FIRM_ADDS_COMPANIES if _firm_adds_companies(companies) else "",
            "firm": False,
            # a new install that can hold a firm profile: "Many clients?"
            "firm_offer": not companies,
        }

    def remove_from_list(self, filename: str) -> dict:
        """Take a company whose file is missing off the list (#1054): the
        list's entry only, never a file; a company whose file is there is
        refused with a sentence."""
        from app.services import company_service

        if install_has_firm():
            return {"success": False, "error": FIRM_OPENS_AT_SIGN_IN}
        try:
            return company_service.remove_missing_from_list(str(filename or ""))
        except Exception as exc:  # surfaced in the picker, not a traceback
            return {"success": False, "error": str(exc)}

    def create_company(self, name: str, company_type: str = "business") -> dict:
        from app.services import company_service

        # A firm's install (#1961): only a firm administrator adds a
        # company, and nobody has signed in at this list.
        if install_has_firm():
            return {"success": False, "error": FIRM_ADDS_COMPANIES}
        if _firm_adds_companies(company_service.manifest_list_companies()):
            return {"success": False, "error": FIRM_ADDS_COMPANIES}
        try:
            return company_service.manifest_create_company(
                name, company_type=company_type
            )
        except Exception as exc:  # surfaced in the picker, not a traceback
            return {"success": False, "error": str(exc)}

    def show_picker(self) -> dict:
        """Back to the company picker without closing the app.

        Signing out used to reload the same company's login screen; the
        only way to another company, or to see who the users are, was to
        quit and relaunch — and the Companies page said exactly that. The
        server for the open company is stopped and the picker page is
        loaded back into this window. The load is scheduled rather than
        done inside this call, for the same reason open_company hands its
        URL back instead of navigating: pywebview resolves a JS promise on
        the page that made the call, and that page is about to be gone.
        """
        if self._firm_serving() and install_has_firm():
            # The window on a firm's install (#1961) has no list of company
            # files to go back to: the server keeps running, and the window
            # goes to its first page, the firm's sign-in (or, for someone
            # still signed in, their companies).
            window = self._window
            url = self._firm_url()

            def _reload():
                time.sleep(0.15)
                try:
                    if window is not None:
                        window.load_url(url)
                except Exception:
                    pass

            threading.Thread(target=_reload, daemon=True).start()
            return {"success": True, "firm": True}
        # A firm's server with no firm profile (none was made after "Many
        # clients", or it was removed): stopped like a company's, and the
        # list of company files is this install's first page again.
        _FIRM_WINDOW["on"] = False
        _FIRM_WINDOW["keys"].clear()
        # The open company's server becomes the one being closed: from here
        # either this switch or the window's close stops it, never both.
        with self._own_lock:
            proc, self._server = self._server, None
            if proc is not None:
                self._closing_server, self._closing_stopper = proc, ""
        self._recovery_key = ""
        self._auto_open = False  # the person asked for the picker; show it
        window = self._window
        # An AI assistant's call running in this company answers before its
        # server stops, and a new one waits for the next company (#1401).
        running = self._hold_assistant(proc, 0)
        if not running:
            if self._claim_closing(proc, "switch"):
                stop_server(proc)
            self._closed(proc)
        else:
            self._closing_text = SWITCH_WAITING

            def _close():
                try:
                    left = self._hold_assistant(proc, SWITCH_HOLD_SECONDS)
                    if self._claim_closing(proc, "switch"):
                        stop_server(proc)
                    if left:
                        print(
                            f"Switch company: {left} AI assistant call(s) still "
                            f"running after {SWITCH_HOLD_SECONDS:.0f} s; the "
                            "company was closed anyway."
                        )
                    self._closing_text = SWITCH_CUT_OFF if left else ""
                finally:
                    self._closed(proc)

            closer = threading.Thread(target=_close, daemon=True)
            with self._own_lock:
                self._closing_thread = closer
            closer.start()

        def _load():
            time.sleep(0.15)
            try:
                if window is not None:
                    try:
                        window.set_title(WINDOW_TITLE)  # no company open (W-206)
                    except Exception:
                        pass
                    window.load_html(PICKER_HTML)
            except Exception:
                pass  # the picker is a convenience; the app is still running

        threading.Thread(target=_load, daemon=True).start()
        return {"success": True}

    def _claim_closing(self, proc, who: str) -> bool:
        """Whether ``who`` (the switch, or the window's close) is the one to
        stop the server being closed: the first to ask, once."""
        with self._own_lock:
            if proc is None or self._closing_server is not proc:
                return False
            if self._closing_stopper:
                return False
            self._closing_stopper = who
            return True

    def _closed(self, proc) -> None:
        """The switch is done with the server it was closing."""
        with self._own_lock:
            if self._closing_server is proc:
                self._closing_server = None
                self._closing_stopper = ""
                self._closing_thread = None

    def _stop_for_close(self) -> None:
        """The window is closing: stop the company's server, once. A server
        a Switch company is still closing is stopped here if the switch has
        not begun to stop it; if it has, its stop is waited for instead."""
        with self._own_lock:
            proc, self._server = self._server, None
            closing, closer = self._closing_server, self._closing_thread
        if closing is not None and self._claim_closing(closing, "window"):
            if proc is None:
                proc = closing
            else:  # a company opened while the last one was closing
                stop_server(closing)
        elif closing is not None and closer is not None:
            closer.join(SWITCH_STOP_JOIN)  # the switch is stopping it
        stop_server(proc)

    def closing(self) -> dict:
        """For the picker (#1401): whether the company left is still
        closing, waiting on an AI assistant's call, and what to say."""
        return {
            "closing": self._closing_server is not None,
            "text": self._closing_text,
        }

    def _hold_assistant(self, proc, wait: float) -> int:
        """Ask the company's server to hold the AI assistant's new calls and
        to wait up to ``wait`` seconds for those running (#1401). The number
        still running; 0 when there is no connection, no server, or no
        answer (the switch then goes on as before)."""
        from app.services import desktop_window, switchboard_link

        if proc is None or proc.poll() is not None:
            return 0
        try:
            # only a kept connection runs the assistant's line
            if not os.path.lexists(switchboard_link.link_path()):
                return 0
        except Exception:
            return 0
        request = urllib.request.Request(
            f"http://127.0.0.1:{self._port}/api/auth/window-closing",
            data=json.dumps({"wait": wait}).encode("utf-8"),
            method="POST",
            headers={
                "Content-Type": "application/json",
                desktop_window.SECRET_HEADER: self._window_secret,
            },
        )
        # straight to this computer's server, never through a proxy
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=wait + 10) as resp:
                out = json.loads(resp.read().decode("utf-8") or "{}")
        except (OSError, ValueError):
            return 0
        left = out.get("in_flight") if isinstance(out, dict) else None
        return left if isinstance(left, int) and left > 0 else 0

    def open_company(self, filename: str) -> dict:
        """Launch the company's server and hand the URL back to the picker
        page's own JS to navigate to, once this call has resolved.

        Previously this method navigated the window itself
        (self._window.load_url(...)) before returning. That's a race:
        pywebview delivers a JS promise's return value by finding the
        call still pending on the (now-navigated-away) page, so on a
        fast launch the picker page was already gone by the time
        pywebview tried to resolve it -- 'window.pywebview.
        _returnValuesCallbacks.open_company... is not a function' in a
        background thread. Returning the url and letting the caller
        navigate AFTER the call resolves avoids the race entirely.
        """
        if install_has_firm() or self._firm_serving():
            # a firm's install (#1961): companies open after the sign-in
            return {"success": False, "error": FIRM_OPENS_AT_SIGN_IN}
        self._prepare_server()
        try:
            self._server = launch_company(
                filename,
                self._port,
                output=self._log_fh,
                on_progress=self._set_startup_status,
            )
        except LockedCompany as exc:
            # the desktop's own key (#290): the picker asks for an
            # administrator's sign-in, or the recovery key
            from app.services import company_keyring, company_service

            ring = company_keyring.load(company_service.company_db_path(filename))
            return {
                "success": False,
                "locked": True,
                "error": str(exc),
                "admins": company_keyring.admins(ring),
            }
        except Exception as exc:
            return {"success": False, "error": str(exc)}
        return {"success": True, "url": f"http://127.0.0.1:{self._port}"}

    def unlock_company(
        self,
        filename: str,
        username: str = "",
        password: str = "",
        recovery_key: str = "",
    ) -> dict:
        """Unlock an encrypted company file with an administrator's sign-in
        or its recovery key (#290), then launch it. The key goes to the
        server child through its environment, as a launcher-resolved key
        does; nothing is written anywhere."""
        from app.services import company_keyring, company_service

        if install_has_firm() or self._firm_serving():
            return {"success": False, "error": FIRM_OPENS_AT_SIGN_IN}
        db_path = company_service.company_db_path(filename)
        if db_path is None:
            return {
                "success": False,
                "error": f"Invalid company file name: {filename!r}",
            }
        try:
            key = company_keyring.unlock(
                db_path, username=username, password=password, recovery_key=recovery_key
            )
        except company_keyring.Locked as exc:
            return {"success": False, "locked": True, "error": str(exc)}
        # opened with the recovery key: the sign-in page offers a new
        # administrator password, and the reset is proven by this key (#719)
        self._prepare_server((recovery_key or "").strip())
        try:
            self._server = launch_company(
                filename,
                self._port,
                output=self._log_fh,
                key=key,
                on_progress=self._set_startup_status,
            )
        except Exception as exc:
            return {"success": False, "error": str(exc)}
        return {"success": True, "url": f"http://127.0.0.1:{self._port}"}

    def _choose_backup_file(self) -> str | None:
        """The system's Open dialog, for a backup file; None when it is
        dismissed."""
        import webview

        window = self._window
        if window is None:
            return None
        chosen = window.create_file_dialog(
            webview.OPEN_DIALOG,
            directory=str(_backup_dialog_folder()),
            allow_multiple=False,
            file_types=("SlowBooks Pro backup (*.db)", "All files (*.*)"),
        )
        if not chosen:
            return None
        return str(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)

    def open_backup(self, recovery_key: str = "") -> dict:
        """Open a backup (#1312): the person picks a backup file, it is
        added to the company list as a company of its own, and opened at its
        sign-in screen.

        Called with no recovery key, it shows the Open dialog. An encrypted
        backup answers {"needs_key": True}; the page asks for the recovery
        key and calls again with it, for the same file. Returns {"success":
        True, "url"} to navigate to, {"cancelled": True}, or {"success":
        False, "error"} with nothing added.

        Only from the first screen: while a company is open (this bridge is
        the app window's too) it is refused before anything is asked or
        added, so the open company's server and key are never replaced."""
        if install_has_firm():
            # a firm's install (#1961): a firm administrator opens a backup
            # as a company after signing in (Settings, Firm)
            self._backup_choice = None
            return {"success": False, "error": FIRM_OPENS_AT_SIGN_IN}
        if self._server is not None and self._server.poll() is None:
            self._backup_choice = None
            return {
                "success": False,
                "error": (
                    "Open a backup from the company list: go back to it "
                    "first. Nothing was changed."
                ),
            }
        # the page's status line follows this from the moment the file is
        # chosen: no line from an earlier open while the dialog is up
        self._set_startup_status("")
        if not (recovery_key or "").strip() or self._backup_choice is None:
            try:
                chosen = self._choose_backup_file()
            except Exception as exc:
                return {"success": False, "error": str(exc)}
            if chosen is None:
                self._backup_choice = None
                return {"success": False, "cancelled": True}
            self._backup_choice = chosen
        return self._open_backup_path(self._backup_choice, recovery_key)

    def _open_backup_path(self, path: str, recovery_key: str = "") -> dict:
        from app.services import backup_files

        # the dialog has returned: the page's start-up watch shows these
        self._set_startup_status("Opening the backup")
        out = backup_files.add_company_from_backup(
            path, recovery_key, on_progress=self._set_startup_status
        )
        if not out.get("success"):
            self._set_startup_status("")
            asks = out.get("code") in ("needs_key", "wrong_recovery_key")
            if not asks:
                self._backup_choice = None
            return {
                "success": False,
                "error": out.get("error") or "Could not open the backup.",
                "code": out.get("code"),
                "needs_key": asks,
            }
        self._backup_choice = None
        self._set_startup_status(f"Starting {out['name']}")
        self._prepare_server(out.get("recovery_key") or "")
        try:
            self._server = launch_company(
                out["file"],
                self._port,
                output=self._log_fh,
                key=out.get("key"),
                # the server's own start-up lines; its "" (nothing to say
                # yet) keeps the line above on screen
                on_progress=lambda text: text and self._set_startup_status(text),
            )
        except Exception as exc:
            self._set_startup_status("")
            return {
                "success": False,
                "added": True,
                "error": f"{out['name']} was added to the list, but could not be "
                f"opened: {exc}",
            }
        return {
            "success": True,
            "url": f"http://127.0.0.1:{self._port}",
            "name": out["name"],
            "file": out["file"],
        }

    def reset_admins(self) -> dict:
        """The administrators whose password the window may set (W-125),
        asked for here with this run's window secret: the sign-in page's own
        address tells a browser on this computer no names. Returns
        {"success": True, "admins": [...], "multi_user": bool} or
        {"success": False}."""
        from app.services import desktop_window

        request = urllib.request.Request(
            f"http://127.0.0.1:{self._port}/api/auth/reset-at-computer",
            method="GET",
            headers={desktop_window.SECRET_HEADER: self._window_secret},
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=30) as resp:
                out = json.loads(resp.read().decode("utf-8") or "{}")
        except (OSError, ValueError):
            return {"success": False}
        admins = out.get("admins")
        return {
            "success": True,
            "admins": [str(a) for a in admins] if isinstance(admins, list) else [],
            "multi_user": bool(out.get("multi_user")),
        }

    def reset_admin_password(self, username: str = "", new_password: str = "") -> dict:
        """The sign-in page's "Set a new administrator password" (#719).
        Sent from here, not from the page, with this run's window secret,
        and with the recovery key when the company was opened with one: a
        browser has neither, so it cannot make the same request. Returns
        {"success": True, "username", "multi_user"} or {"success": False,
        "error"}; the page then signs in with the new password itself."""
        from app.services import desktop_window

        body = json.dumps(
            {
                "username": str(username or "") or None,
                "new_password": str(new_password or ""),
                "recovery_key": self._recovery_key or None,
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            f"http://127.0.0.1:{self._port}/api/auth/reset-at-computer",
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                desktop_window.SECRET_HEADER: self._window_secret,
            },
        )
        # straight to this computer's server, never through a proxy the
        # environment names: the secret does not leave the machine
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=60) as resp:
                out = json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read().decode("utf-8")).get("detail")
            except Exception:
                detail = None
            if not isinstance(detail, str):
                detail = "The new password could not be set."
            return {"success": False, "error": detail}
        except OSError:
            return {
                "success": False,
                "error": "The company is not open. Open it from the company list, then try again.",
            }
        return {
            "success": True,
            "username": out.get("username") or "",
            "multi_user": bool(out.get("multi_user")),
        }

    def _firm_reset_call(self, method: str, body: dict | None):
        """GET or POST /api/auth/firm/reset-at-computer on this computer's
        own server, with this run's window secret and never through a proxy.
        Returns (answer, error sentence)."""
        from app.services import desktop_window

        headers = {desktop_window.SECRET_HEADER: self._window_secret}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            f"http://127.0.0.1:{self._port}/api/auth/firm/reset-at-computer",
            data=data,
            method=method,
            headers=headers,
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8") or "{}"), ""
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read().decode("utf-8")).get("detail")
            except Exception:
                detail = None
            if not isinstance(detail, str):
                detail = "The new password could not be set."
            return None, detail
        except (OSError, ValueError):
            return None, (
                "The company is not open. Open it from the company list, then try again."
            )

    def reset_firm_admins(self) -> dict:
        """The firm administrators whose password the window may set
        (#1961), asked for with this run's window secret. Returns
        {"success": True, "admins": [...]} or {"success": False}."""
        out, _error = self._firm_reset_call("GET", None)
        if out is None:
            return {"success": False}
        admins = out.get("admins")
        return {
            "success": True,
            "admins": [str(a) for a in admins] if isinstance(admins, list) else [],
        }

    def reset_firm_admin_password(
        self, username: str = "", new_password: str = ""
    ) -> dict:
        """The firm sign-in's "Set a new firm administrator password"
        (#1961): sent from here with this run's window secret, and the
        recovery key when the company was opened with one, as the company
        administrator's reset is. Returns {"success": True, "username"} or
        {"success": False, "error"}; the page then signs in itself."""
        out, error = self._firm_reset_call(
            "POST",
            {
                "username": str(username or "") or None,
                "new_password": str(new_password or ""),
                "recovery_key": self._recovery_key or None,
            },
        )
        if out is None:
            return {"success": False, "error": error}
        return {"success": True, "username": out.get("username") or ""}

    # -- Serve this office from this computer (#1961) -----------------------

    def office_serving_state(self) -> dict:
        """What this computer can do about serving the office, in words the
        page shows as they are. ``refusal`` is "" when Serve can be started
        here; ``needs_sign_in`` is True when this computer has company files,
        so Serve has to be asked for by an administrator signed in to one
        (serve_office then wants the server's ticket)."""
        from app.services import office_serving

        computer = _this_computer()
        served = _serves_the_office()
        refusal = ""
        warning = ""
        try:
            if sys.platform != "win32":
                refusal = office_serving.location_refusal(
                    computer, None, office_serving.INSTALL_SCRIPT
                )
            elif served:
                refusal = office_serving.ALREADY_SERVED
            else:
                windows = _windows_seam()
                refusal = office_serving.start_refusal(computer, windows, _office_probe)
                if not refusal and windows.served_before():
                    warning = office_serving.SERVED_BEFORE_WARNING
        except Exception as exc:
            print(f"Serve the office: this computer could not be checked: {exc!r}")
            refusal = office_serving.COULD_NOT_ASK
        since = office_serving.served_since(computer.data_dir)
        return {
            "platform": sys.platform,
            "served": served,
            "refusal": refusal or "",
            # said before the permission prompt, when Serve can be started
            "warning": warning,
            "needs_sign_in": office_serving.has_books(computer.data_dir),
            "sign_in_first": office_serving.SIGN_IN_FIRST,
            "what_will_happen": list(office_serving.WHAT_WILL_HAPPEN),
            "what_stopping_does": list(office_serving.WHAT_STOPPING_DOES),
            "addresses": _office_addresses(),
            "local_address": office_serving.LOCAL_ADDRESS,
            "guide": office_serving.GUIDE_URL,
            "served_since": since,
        }

    def _take_office_ticket(self, ticket: str) -> bool:
        """The server's word that an administrator signed in to the open
        company asked for this: made with this run's window secret, two
        minutes long, taken once."""
        from app.services import office_serving

        ticket = str(ticket or "")
        if not office_serving.ticket_is_good(
            ticket, office_serving.ACTION_SERVE, self._window_secret
        ):
            return False
        with self._own_lock:
            if ticket in self._office_tickets:
                return False
            self._office_tickets.add(ticket)
        return True

    def serve_office(self, ticket: str = "") -> dict:
        """Serve this office from this computer: Windows asks for
        permission, the shipped set-up script runs, and the answer says how
        it ended ({"state": "serving" | "declined" | "refused" | "failed",
        "message", "notes", "addresses", "local_address", "log", "guide",
        "window_closed_company"}).

        With company files on this computer the call needs the ticket that
        POST /api/server-edition/office/serve gives an administrator signed
        in at this window. With none (a first run, before any company
        exists) there is nobody to sign in and nothing to copy, and the
        call is allowed as it is: Windows' own prompt is the permission."""
        from app.services import office_serving

        computer = _this_computer()
        if computer.platform != "win32":
            return office_serving.refused(
                office_serving.location_refusal(
                    computer, None, office_serving.INSTALL_SCRIPT
                )
            )
        if office_serving.has_books(computer.data_dir):
            if not self._take_office_ticket(ticket):
                return office_serving.refused(office_serving.SIGN_IN_FIRST)
        if not self._office_lock.acquire(blocking=False):
            return office_serving.refused(
                "The set-up is already under way in this window."
            )
        try:
            print("Serve the office: asking Windows for permission.")
            try:
                result = office_serving.start(
                    computer, _windows_seam(), _office_probe, _office_addresses()
                )
            except Exception as exc:
                print(f"Serve the office: could not be started: {exc!r}")
                result = office_serving.refused(office_serving.COULD_NOT_ASK)
            print(
                f"Serve the office: {result['state']}"
                f" (the set-up's exit code: {result.get('exit_code', 'none')};"
                f" Windows' error: {result.get('windows_error', 'none')})."
            )
            # The script stops this window's own server before it copies the
            # books. Say what is true of it now, whatever the ending was.
            with self._own_lock:
                proc = self._server
            gone = proc is not None and proc.poll() is not None
            if result["state"] == "serving":
                office_serving.write_marker(computer.data_dir)
                if proc is not None and not gone:
                    stop_server(proc)  # it must not be worked in any more
                    gone = True
            if gone:
                with self._own_lock:
                    if self._server is proc:
                        self._server = None
                self._recovery_key = ""
            result["window_closed_company"] = bool(gone or result["state"] == "serving")
            return result
        finally:
            self._office_lock.release()

    def stop_serving_office(self) -> dict:
        """Stop serving the office from this computer, through the shipped
        uninstall script. The served books are not this account's to read,
        so nobody is signed in here: Windows' prompt, which only one of this
        computer's administrators can answer, is the permission."""
        from app.services import office_serving

        computer = _this_computer()
        if computer.platform != "win32":
            return office_serving.refused(office_serving.NOT_SERVING)
        if not self._office_lock.acquire(blocking=False):
            return office_serving.refused("This is already under way in this window.")
        try:
            print("Stop serving the office: asking Windows for permission.")
            try:
                result = office_serving.stop(computer, _windows_seam(), _office_probe)
            except Exception as exc:
                print(f"Stop serving the office: could not be started: {exc!r}")
                result = office_serving.refused(office_serving.COULD_NOT_ASK)
            print(f"Stop serving the office: {result['state']}.")
            if result["state"] == "stopped":
                office_serving.mark_stopped(computer.data_dir)
            since = office_serving.served_since(computer.data_dir)
            # a firm's install has no company list in this window: it opens
            # on the firm's sign-in (2.35.0-rc.1 round 2)
            firm = result["state"] == "stopped" and install_has_firm()
            result["copies_note"] = (
                (
                    "SlowBooks Pro on this computer opens your own copies"
                    if firm
                    else "The company list on this computer shows your own copies"
                )
                + (
                    f", as they were on {since}."
                    if since
                    else ", as they were when serving started."
                )
            )
            if firm:
                result["after_label"] = "Open SlowBooks Pro"
            self._auto_open = False  # the list, not the last company's sign-in
            return result
        finally:
            self._office_lock.release()

    def office_waiting_state(self) -> dict:
        """For the page a serving computer opens on while the served books
        do not answer: the day serving started, or ""."""
        from app.services import office_serving

        return {"served_since": office_serving.served_since(get_data_dir())}

    def office_try_again(self) -> dict:
        """Ask the served books again; when they answer, the window goes to
        the serving computer's own page."""
        served = _serves_the_office()
        window = self._window
        if served and window is not None:
            try:
                window.load_html(OFFICE_HOST_HTML)
            except Exception:
                return {"served": False}
        return {"served": served}

    def open_own_copies(self) -> dict:
        """The company list of this account's own copies, on the person's
        own press from the page that says whose books they are. Nothing is
        opened by itself, and the computer stays marked as serving: the
        next start asks the served books again."""
        return self.show_picker()

    def open_served_office(self) -> dict:
        """Open the served copy in this computer's browser, then close the
        window when it was left with no books behind it (Serve just ran).
        The address is this computer's own, fixed."""
        import webbrowser

        from app.services import office_serving

        if not _serves_the_office():
            return {"success": False, "error": office_serving.NOT_SERVING}
        webbrowser.open(office_serving.LOCAL_ADDRESS)
        window = self._window
        with self._own_lock:
            company_open = self._server is not None
        if window is not None and not company_open:

            def _close():
                time.sleep(0.5)
                try:
                    window.destroy()
                except Exception:
                    pass  # the person closes it

            threading.Thread(target=_close, daemon=True).start()
        return {"success": True}


# The lowest Microsoft Edge WebView2 runtime the app's window works on. Two
# floors meet here, and this is the higher one:
#   * The window. pywebview 6.2.1 always sets the WinForms control's
#     CreationProperties.IsInPrivateModeEnabled, and with it set the control
#     asks the runtime for ICoreWebView2Environment10 (multiple profiles),
#     which Microsoft made stable in SDK 1.0.1210.39, "for Runtime
#     101.0.1210.39 or later". On an older runtime the control fails to
#     start, pywebview only logs it, and the window stays white with nothing
#     in it (a support email on 2.29.2: "Full white screen on startup ... no
#     menus or sidebars").
#   * The page. The app's JavaScript needs Chromium 93 (Object.hasOwn);
#     tests/test_webview2_floor.py keeps this constant at or above every
#     browser feature the code uses.
# pywebview's own check asks only for 86 (winforms._is_chromium), so any
# runtime from 86 up to this one opened the white window. The installer's
# IsWebView2Current compares against the same number
# (tests/test_windows_packaging.py keeps the two equal).
MIN_WEBVIEW2 = "101.0.1210.39"

# Where a WebView2 runtime registers its version (a 'pv' value under
# EdgeUpdate\Clients\{guid}): the Evergreen runtime, then the Microsoft Edge
# preview channels a WebView2 app also runs on, in the order the WebView2
# loader tries them by default, most stable first (Microsoft's
# ChannelSearchKind). pywebview's own check reads the same four.
WEBVIEW2_CLIENTS = (
    "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",  # WebView2 Runtime
    "{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}",  # Microsoft Edge Beta
    "{0D50BFEC-CD6A-4F9A-964C-C7416E3ACB10}",  # Microsoft Edge Dev
    "{65C35B14-6C1D-4122-AC46-7148CC9D6497}",  # Microsoft Edge Canary
)


def _version_parts(text) -> tuple[int, ...] | None:
    """'130.0.2849.80' -> (130, 0, 2849, 80), padded to four numbers. None
    for anything that is not a version, and for 0.0.0.0, which is what an
    uninstalled runtime leaves behind (Microsoft's docs)."""
    try:
        parts = tuple(int(p) for p in str(text).strip().split("."))
    except ValueError:
        return None
    if not any(parts):
        return None
    return parts + (0,) * (4 - len(parts))


def _webview2_version() -> str | None:
    """The version of the WebView2 runtime the window would run on, or None
    when there is none. (Windows only; None anywhere else.)

    Same detection Microsoft documents (and pywebview itself uses): a
    runtime registers a 'pv' version under an EdgeUpdate key, per machine
    (HKLM) or per user (HKCU). The first channel installed is the one the
    WebView2 loader uses, so it is the one that counts; within it, the
    highest version its keys name.
    """
    if sys.platform != "win32":
        return None
    import winreg

    for guid in WEBVIEW2_CLIENTS:
        key_paths = [
            (
                winreg.HKEY_LOCAL_MACHINE,
                rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}",
            ),
            (
                winreg.HKEY_LOCAL_MACHINE,
                rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}",
            ),
            (
                winreg.HKEY_CURRENT_USER,
                rf"Software\Microsoft\EdgeUpdate\Clients\{guid}",
            ),
        ]
        found = []
        for root, path in key_paths:
            try:
                with winreg.OpenKey(root, path) as key:
                    pv, _ = winreg.QueryValueEx(key, "pv")
            except OSError:
                continue
            if _version_parts(pv):
                found.append(str(pv).strip())
        if found:
            return max(found, key=_version_parts)
    return None


def _webview2_status() -> tuple[str, str | None]:
    """("missing" | "old" | "ok", the version found). Off Windows there is
    no WebView2 to check, and the answer is ("ok", None).

    This must be checked HERE, before opening the window: pywebview does
    NOT fail when WebView2 is missing -- even with gui='edgechromium'
    forced it silently falls back to the legacy IE/MSHTML control, where
    neither the app's JavaScript nor the js_api bridge works (endless
    "SyncRoot ... maximum recursion depth exceeded" spam, dead buttons).
    An old runtime fails as quietly: below MIN_WEBVIEW2 the window opens
    white and stays white.
    """
    if sys.platform != "win32":
        return "ok", None
    version = _webview2_version()
    if version is None:
        return "missing", None
    if _version_parts(version) < _version_parts(MIN_WEBVIEW2):
        return "old", version
    return "ok", version


def _webview2_installed() -> bool:
    """Is a Microsoft WebView2 runtime present, whatever its version?
    (Windows only; True anywhere else.) _webview2_status says whether it is
    new enough."""
    return _webview2_status()[0] != "missing"


WEBVIEW2_URL = "https://developer.microsoft.com/microsoft-edge/webview2/"
WINDOWS_INSTALLER = "SlowBooksPro-Setup-x64.exe"


def _no_webview2_message() -> str:
    """What to tell someone whose machine has no WebView2 runtime.

    Issue #149: the portable zip carries no bootstrapper (the installer
    does), so this is the first thing a user of it sees on a fresh
    Windows image. The old text ended "python desktop_launcher.py
    --no-window" — an instruction the installed build cannot follow,
    because it has no Python and no such file. Sixth appearance of that
    class. The frozen build is told the two things it CAN do.
    """
    if FROZEN:
        return (
            "SlowBooks Pro needs the Microsoft Edge WebView2 runtime to show "
            "its window, and this computer does not have it.\n"
            "\n"
            "Two ways to fix that:\n"
            f"  1. Install the runtime from Microsoft: {WEBVIEW2_URL}\n"
            f"  2. Or install SlowBooks Pro with its installer, {WINDOWS_INSTALLER}, "
            "which sets the runtime up for you.\n"
        )
    return (
        "The Microsoft WebView2 runtime is not installed, so the app window "
        "cannot open properly.\n"
        f"Install it from: {WEBVIEW2_URL}\n"
        "You can also start without a native window:\n"
        "    python desktop_launcher.py --no-window"
    )


def _ask_yes_no(message: str, title: str = PRODUCT_NAME) -> bool:
    """A native Yes/No box (Windows only; False anywhere it cannot ask)."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        MB_YESNO, MB_ICONWARNING, IDYES = 0x4, 0x30, 6
        return (
            ctypes.windll.user32.MessageBoxW(
                0, message, title, MB_YESNO | MB_ICONWARNING
            )
            == IDYES
        )
    except Exception:
        return False


def _update_install():
    """This install as automatic updates see it (#1991), and the Windows
    helpers when this is Windows. (None, None) where there is no such
    thing: a copy run from source, or another system."""
    if not FROZEN or sys.platform not in ("win32", "darwin"):
        return None, None
    from app.services import auto_update_host

    win = None
    if sys.platform == "win32":
        from app.services import auto_update_windows as win
    install = auto_update_host.detect(
        platform=sys.platform,
        frozen=True,
        desktop=True,
        server_mode=False,
        exe_dir=Path(sys.executable).resolve().parent,
        win=win,
    )
    return install, win


# This copy among the copies of the app this person has running (#1991):
# auto_update_lock.Copies once _this_copy_is_here has run, else None.
_update_copies = None


def _this_copy_is_here() -> None:
    """Hold this copy's share of the update's lock for as long as the
    process runs. The app's own lock is one per data folder, so a second
    window on another data folder is allowed, and the update's record is
    one per person: the install step runs only in a copy that is alone.
    Held whether or not automatic updates are on, so that a copy started
    before they were turned on is known to the others. Never raises: a
    copy with no share opens as usual, and installs nothing itself."""
    global _update_copies
    try:
        install, _win = _update_install()
        if install is None or not install.offered or install.places is None:
            return
        from app.services import auto_update_lock

        copies = auto_update_lock.Copies(install.places.home)
        if not copies.here():
            print("INFO: this copy has no share of the update's lock.")
        _update_copies = copies
    except Exception as exc:
        print(f"WARNING: could not note this copy for automatic updates: {exc!r}")


def _alone() -> bool:
    """Whether this is the only copy of the app running for this person."""
    return _update_copies is not None and _update_copies.alone()


def _automatic_update(when: str) -> bool:
    """Install updates automatically (#1991), the desktop app's part, run
    with no server running: ``when`` is "start" or "close". Everything it
    decides is in app/services/auto_update_desktop.py (Closed); this hands
    it the computer. True when the installer was started: it replaces this
    program, so the launcher exits without opening a window. Never raises,
    and never keeps the app from opening or closing."""
    if not FROZEN or sys.platform not in ("win32", "darwin"):
        return False
    try:
        from datetime import timezone

        from app.services import app_update, auto_update_desktop

        install, win = _update_install()
        if install is None or not install.offered:
            return False
        closed = auto_update_desktop.Closed(
            install,
            clock=lambda: datetime.now(timezone.utc),
            backups=auto_update_desktop.backup_listed_companies,
            start_installer=app_update.start_installer,
            hold=win.hold_open if win is not None else None,
            ask=_ask_yes_no,
            # the published list, asked only when the app's own check has
            # not seen the staged version named within the last day
            fetch=lambda: app_update.fetch_manifest(auto_update_desktop.LIST_TIMEOUT),
            open_image=lambda path: app_update.launch(path, "macos"),
            tell=lambda text: _show_error_box(text, error=False),
            # only in the one copy running: another copy's server is up
            alone=_alone,
        )
        word = ""
        try:
            word = closed.run(when)
        finally:
            # whatever was held to be alone is let go of, and the share is
            # held again, unless the installer is now replacing this copy
            if _update_copies is not None and word != "installing":
                _update_copies.share_again()
        if word not in ("off", "nothing"):
            print(f"INFO: automatic update at {when}: {word}")
        return word == "installing"
    except Exception as exc:
        print(f"WARNING: the automatic update step failed: {exc!r}")
        return False


def _hold_until_dismissed(message: str, title: str = PRODUCT_NAME) -> None:
    """Block on a native OK box (Windows); elsewhere, wait for Ctrl+C."""
    if sys.platform == "win32":
        try:
            import ctypes

            MB_ICONINFORMATION = 0x40
            ctypes.windll.user32.MessageBoxW(0, message, title, MB_ICONINFORMATION)
            return
        except Exception:
            pass
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


def _old_webview2_message(version: str) -> str:
    """What to tell someone whose WebView2 runtime is older than
    MIN_WEBVIEW2: the version found, the version needed, and the same ways
    out a missing runtime has. A reinstall is one of them now that the
    installer updates an old runtime; before, it ran Microsoft's
    bootstrapper only when there was none ("I have tried reinstalling as
    well", the support email)."""
    why = (
        "SlowBooks Pro needs a newer Microsoft Edge WebView2 runtime to show "
        f"its window. This computer has version {version}; SlowBooks Pro needs "
        f"{MIN_WEBVIEW2} or later.\n"
    )
    if FROZEN:
        return why + (
            "\n"
            f"Update it from Microsoft: {WEBVIEW2_URL}\n"
            f"or run the SlowBooks Pro installer, {WINDOWS_INSTALLER}, again, "
            "which updates it. (A runtime installed for everyone on this "
            "computer can only be updated by an administrator.)\n"
        )
    return why + (
        f"Update it from Microsoft: {WEBVIEW2_URL}\n"
        "You can also start without a native window:\n"
        "    python desktop_launcher.py --no-window"
    )


def _run_without_webview2(port: int, log_fh=None, msg: str | None = None) -> int:
    """The window cannot open: no WebView2 runtime, or (with ``msg``, the
    old-runtime message) one too old to draw it. Say why in terms the
    reader can act on and, on Windows, offer the one thing that works
    without the runtime: the app in the system browser, held open by a box
    the user closes to stop it. Verified by unit test with a fake registry;
    the end-to-end on a machine with the runtime genuinely absent needs a
    scratch VM (issue #149) and is recorded as uncovered, not as passed."""
    msg = msg or _no_webview2_message()
    print(msg)
    if not _ask_yes_no(msg + "\nOpen SlowBooks Pro in your web browser instead?"):
        _show_error_box(msg)
        return 1
    return run_in_browser(port, log_fh)


def run_in_browser(port: int, log_fh=None) -> int:
    """Serve on loopback and open the system browser on it."""
    import webbrowser

    proc = _start_default_company(port, output=log_fh)
    if proc is None:
        return 1
    url = f"http://127.0.0.1:{port}"
    print(f"SlowBooks Pro is running at {url}")
    webbrowser.open(url)
    try:
        _hold_until_dismissed(
            f"SlowBooks Pro is open in your web browser at {url}\n"
            "\n"
            "Keep this box open while you work. Click OK to stop SlowBooks Pro."
        )
    finally:
        stop_server(proc)
    return 0


def _show_error_box(
    message: str,
    mailto: str | None = None,
    title: str = PRODUCT_NAME,
    error: bool = True,
) -> None:
    """Best-effort native popup for fatal errors -- used in --hidden mode,
    where there's no visible console to print to. No-op on unsupported
    platforms, or if it fails for any reason.

    When ``mailto`` is given the dialog offers an "Email support" choice that
    opens the user's mail program with the error already written (the same
    in-app Contact support feature, from the one place the app never started).
    ``error=False`` is for something to know that is not a fault."""
    try:
        if sys.platform == "darwin":
            buttons = (
                ' buttons {"Email support", "OK"} default button "OK"' if mailto else ""
            )
            result = subprocess.run(
                [
                    "/usr/bin/osascript",
                    "-e",
                    "on run argv",
                    "-e",
                    f'display alert "{title}" message (item 1 of argv) '
                    + ("as critical" if error else "as informational")
                    + buttons,
                    "-e",
                    "end run",
                    "--",
                    message,
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=120,
            )
            if mailto and "Email support" in (result.stdout or ""):
                subprocess.run(["open", mailto], check=False, timeout=15)
            return
        if sys.platform == "win32":
            import ctypes

            if mailto:
                MB_YESNO = 0x4
                MB_ICONERROR = 0x10
                IDYES = 6
                clicked = ctypes.windll.user32.MessageBoxW(
                    0,
                    message + "\n\nEmail support about this now?",
                    title,
                    MB_YESNO | MB_ICONERROR,
                )
                if clicked == IDYES:
                    os.startfile(mailto)  # noqa: S606 — a mailto we built
                return
            MB_ICONERROR, MB_ICONINFORMATION = 0x10, 0x40
            ctypes.windll.user32.MessageBoxW(
                0, message, title, MB_ICONERROR if error else MB_ICONINFORMATION
            )
    except Exception:
        pass


def _support_mailto(log_path, deployment="native") -> str | None:
    """A mailto: to support for the fatal-error dialog, built with the same
    subject/body as the in-app form. No DB is open (the app never started), so
    the log tail is redacted with no name list. Best-effort: None on failure.

    ``deployment`` is passed EXPLICITLY: sd.detect_deployment() reads
    SLOWBOOKS_DESKTOP / SLOWBOOKS_SERVER_MODE, which this launcher only ever
    sets in the SERVER CHILD's env (see _server_env), never its own — so
    detecting it here would mislabel every crashed native install as
    self-managed."""
    try:
        from urllib.parse import quote

        from app import __version__
        from app.services import support_diagnostics as sd

        platform_name = sd.detect_platform()
        env = sd.environment_block(
            __version__, sd.app_commit(), platform_name, sd.python_version(), deployment
        )
        tail, available = sd.read_log_tail(log_path) if log_path else ("", False)
        tail = sd.redact(tail, []) if available else ""
        subject = sd.build_subject(
            __version__, platform_name, deployment, "App failed to start"
        )
        body = sd.build_body(
            "SlowBooks Pro could not start.",
            "The app to open normally.",
            "",
            env,
            tail,
            log_available=available,
        )
        return f"mailto:{sd.SUPPORT_EMAIL}?subject={quote(subject)}&body={quote(body)}"
    except Exception:
        return None


def _compose_serve_banner(port: int, addresses: list[str]) -> str:
    """The 'your team connects at ...' text — shared by the console print,
    the connect-urls.txt drop, and the frozen build's popup."""
    lines = ["SlowBooks Pro — SERVER EDITION mode is running.", ""]
    lines.append("Your team connects at:")
    for addr in addresses or ["<this machine's IP>"]:
        lines.append(f"    http://{addr}:{port}")
    lines += [
        "",
        "Traffic is plain HTTP — trusted networks only.",
        "This server stops when this process is closed.",
    ]
    return "\n".join(lines)


def _announce_serve_lan(port: int) -> None:
    """Make the connect URLs impossible to miss.

    The frozen exe has no console (field report: 'I ran the command and
    nothing happened'), so print alone is useless there. Always write
    connect-urls.txt next to the data, and on frozen Windows also raise a
    non-blocking popup from a daemon thread (the server keeps serving
    behind it)."""
    banner = _compose_serve_banner(port, _lan_addresses())
    print(banner)
    try:
        (get_data_dir() / "connect-urls.txt").write_text(banner, encoding="utf-8")
    except OSError:
        pass
    if FROZEN and sys.platform == "win32":
        import threading

        def _popup():
            try:
                import ctypes

                MB_ICONINFORMATION = 0x40
                ctypes.windll.user32.MessageBoxW(
                    0, banner, "SlowBooks Pro — Server Edition", MB_ICONINFORMATION
                )
            except Exception:
                pass

        threading.Thread(target=_popup, daemon=True).start()


# ---------------------------------------------------------------------------
# Text size for the company picker (#813)
# ---------------------------------------------------------------------------
# The company's pages keep Text size in their own storage (text_size.js);
# the picker, loaded as HTML with no origin, can't read it, so the pages
# hand it to the window and it is kept beside the window's geometry.

TEXT_SIZE_FILE = "text-size.json"
TEXT_SIZES = (100, 115, 125, 150)


def text_size_path() -> Path:
    return get_data_dir() / TEXT_SIZE_FILE


def load_text_size(path: Path | None = None) -> int:
    """The kept size, or 100 when there is none or it is not one of the
    four."""
    path = path or text_size_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 100
    size = raw.get("size") if isinstance(raw, dict) else None
    if isinstance(size, bool) or size not in TEXT_SIZES:
        return 100
    return int(size)


def save_text_size(size, path: Path | None = None) -> bool:
    """Keep one of the four sizes. Never raises: the picker at 100% is no
    reason for an error."""
    try:
        size = int(size)
    except (TypeError, ValueError):
        return False
    if size not in TEXT_SIZES:
        return False
    path = path or text_size_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps({"size": size}), encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------------------
# Window geometry (#681): the company window opens where it was closed
# ---------------------------------------------------------------------------

WINDOW_GEOMETRY_FILE = "window-geometry.json"
DEFAULT_WINDOW_SIZE = (1280, 860)
MIN_WINDOW_SIZE = (900, 600)
# How much of the saved title-bar strip must land on a connected screen for the
# saved position to count as "on screen" -- enough to grab it with the mouse.
_GEOMETRY_GRAB_W = 100
_GEOMETRY_GRAB_H = 40
# Windows parks minimized windows at (-32000, -32000); never save that.
_MINIMIZED_PARK = -30000
# macOS (NEW-199): pywebview's "maximized" there is full screen and its
# maximize() is a resize to the screen, so a saved maximized flag never comes
# back as a real maximize. A resize that fills a screen -- full screen, our own
# maximize(), a title-bar zoom -- is not a new normal size. "Fills" allows a
# few pixels of rounding across and the menu bar (up to 38 px on a notched
# Mac) plus those few pixels down.
_MAC_FILL_SLACK_W = 8
_MAC_FILL_SLACK_H = 48


def window_geometry_path() -> Path:
    return get_data_dir() / WINDOW_GEOMETRY_FILE


def _geometry_int(value) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or abs(value) > 1_000_000:  # NaN or absurd
        return None
    return int(value)


def load_window_geometry(path: Path | None = None) -> dict | None:
    """The saved geometry as {x, y, width, height, maximized}, or None when
    the file is missing, unreadable or malformed. x/y may be None."""
    path = path or window_geometry_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    width = _geometry_int(raw.get("width"))
    height = _geometry_int(raw.get("height"))
    if not width or not height or width < 0 or height < 0:
        return None
    x = _geometry_int(raw.get("x"))
    y = _geometry_int(raw.get("y"))
    if x is None or y is None:
        x = y = None
    return {
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "maximized": raw.get("maximized") is True,
    }


def save_window_geometry(geometry: dict, path: Path | None = None) -> bool:
    """Write the geometry atomically. Never raises: losing the window's
    position is not worth an error on the way out."""
    path = path or window_geometry_path()
    clean = {
        "x": _geometry_int(geometry.get("x")),
        "y": _geometry_int(geometry.get("y")),
        "width": _geometry_int(geometry.get("width")),
        "height": _geometry_int(geometry.get("height")),
        "maximized": geometry.get("maximized") is True,
    }
    if not clean["width"] or not clean["height"]:
        return False
    if clean["x"] is None or clean["y"] is None:
        clean["x"] = clean["y"] = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(clean, indent=2), encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError as exc:
        print(f"Could not save the window position: {exc}")
        return False


def _split_screen(screen) -> tuple[tuple, tuple]:
    """A screen entry is (x, y, width, height), or that followed by the work
    area (x, y, width, height) -- the screen less the taskbar -- where the
    platform reports one. Returns (screen, work area)."""
    full = tuple(screen[:4])
    work = tuple(screen[4:8]) if len(screen) >= 8 else full
    return full, work


def _logical_screens(screens, scale: float) -> list[tuple]:
    """Screens (and their work areas) measured in physical pixels, in the
    logical pixels pywebview's create_window takes and its move and resize
    events give: at 125% a 1920x1080 screen is 1536x864 of them (#1704).
    Rounded inward, so a window clamped to the result is inside the physical
    rectangle once pywebview has multiplied it back up."""
    if not scale or scale <= 0 or scale == 1:
        return [tuple(s) for s in screens]
    result = []
    for screen in screens:
        logical: tuple = ()
        for i in range(0, len(screen), 4):
            x, y, w, h = screen[i : i + 4]
            left, top = math.ceil(x / scale), math.ceil(y / scale)
            right, bottom = math.floor((x + w) / scale), math.floor((y + h) / scale)
            logical += (left, top, right - left, bottom - top)
        result.append(logical)
    return result


def _place_unpositioned(width: int, height: int, maximized: bool, screens) -> dict:
    """A window with no usable saved position: shrunk to the main screen's
    work area. Where the platform reports that area (Windows) the window is
    centered in it, because Windows opens an unplaced window a little down
    from the corner, where one as tall as the work area runs past its bottom
    edge (#1704). Elsewhere the OS places it."""
    geometry = {
        "x": None,
        "y": None,
        "width": width,
        "height": height,
        "maximized": maximized,
    }
    if not screens:
        return geometry
    # the main screen holds the origin; failing that, the largest
    main = [
        s for s in screens if s[0] <= 0 < s[0] + s[2] and s[1] <= 0 < s[1] + s[3]
    ] or [max(screens, key=lambda s: s[2] * s[3])]
    _full, (sx, sy, sw, sh) = _split_screen(main[0])
    width, height = min(width, sw), min(height, sh)
    geometry.update(width=width, height=height)
    if len(main[0]) >= 8:
        geometry.update(x=sx + (sw - width) // 2, y=sy + (sh - height) // 2)
    return geometry


def restore_window_geometry(
    saved: dict | None, screens, platform: str | None = None
) -> dict:
    """Decide where the window opens. ``screens`` is a list of (x, y, width,
    height) for every connected screen, each optionally followed by its work
    area (see _split_screen); ``platform`` defaults to sys.platform. Screens
    and window are in one unit, pywebview's logical pixels (_logical_screens).

    - Nothing saved (missing or malformed file): the default, 1280x860, or
      the main screen's work area where that is smaller
      (_place_unpositioned).
    - Never smaller than the 900x600 minimum, unless the work area is (a
      1920x1080 screen at 200%, #1704): the window always fits the screen.
    - Saved title-bar strip at least 100x40 px on a connected screen: restore
      it there, clamped to that screen's work area (shrunk to fit, then
      shifted so the whole window is on it and clear of the taskbar). When
      several screens qualify, the one holding the window's top-left corner
      wins; failing that, the one with the most title bar on it.
    - Not on any connected screen (a monitor since unplugged): the default.
    - Screen list unknown (empty): the saved size, placed by the OS.
    - macOS: never opens maximized. pywebview's maximize there is only a
      screen-sized resize, not full screen, so the saved normal rectangle
      opens instead; the green button brings full screen back.
    """
    screens = list(screens or ())
    if not saved:
        return _place_unpositioned(*DEFAULT_WINDOW_SIZE, False, screens)
    platform = platform or sys.platform
    width = max(int(saved["width"]), MIN_WINDOW_SIZE[0])
    height = max(int(saved["height"]), MIN_WINDOW_SIZE[1])
    maximized = bool(saved.get("maximized")) and platform != "darwin"
    x, y = saved.get("x"), saved.get("y")
    if not screens or x is None or y is None:
        return _place_unpositioned(width, height, maximized, screens)
    split = [_split_screen(s) for s in screens]

    def _grab_overlap(screen) -> int:
        sx, sy, sw, sh = screen[0]
        ox = min(x + width, sx + sw) - max(x, sx)
        oy = min(y + _GEOMETRY_GRAB_H, sy + sh) - max(y, sy)
        if ox < _GEOMETRY_GRAB_W or oy < _GEOMETRY_GRAB_H:
            return 0
        return ox * oy

    def _holds_corner(screen) -> bool:
        sx, sy, sw, sh = screen[0]
        return sx <= x < sx + sw and sy <= y < sy + sh

    grabbable = [s for s in split if _grab_overlap(s)]
    if not grabbable:
        return _place_unpositioned(*DEFAULT_WINDOW_SIZE, False, screens)
    # An oversized window overlaps its neighbour more than its own screen.
    holding = [s for s in grabbable if _holds_corner(s)]
    best = holding[0] if holding else max(grabbable, key=_grab_overlap)
    sx, sy, sw, sh = best[1]
    width, height = min(width, sw), min(height, sh)
    x = max(sx, min(x, sx + sw - width))
    y = max(sy, min(y, sy + sh - height))
    return {"x": x, "y": y, "width": width, "height": height, "maximized": maximized}


class WindowGeometryTracker:
    """Follows the window's move/resize/maximize events so the normal
    (un-maximized) rectangle can be saved on close. Pure: the event handlers
    take plain numbers, and ``clock`` is injectable for tests.

    On macOS (``platform`` "darwin") a resize that fills one of ``screens``
    counts as a maximize: the normal rectangle is kept, and moves are ignored
    until the window is resized to something smaller again."""

    # Maximizing or minimizing fires resize/move events around the state event
    # (in any order: pywebview runs handlers on threads); those belong to the
    # state change, not to the normal rectangle.
    MAXIMIZE_SETTLE = 1.0

    def __init__(
        self,
        geometry: dict,
        clock=time.monotonic,
        screens=(),
        platform: str | None = None,
    ):
        self._clock = clock
        self._screens = list(screens or ())
        self._mac = (platform or sys.platform) == "darwin"
        self._filling = False
        self.x = geometry.get("x")
        self.y = geometry.get("y")
        self.width = geometry["width"]
        self.height = geometry["height"]
        self.maximized = bool(geometry.get("maximized"))
        self.minimized = False
        self._history: list[tuple[float, tuple]] = []

    def _rect(self) -> tuple:
        return (self.x, self.y, self.width, self.height)

    def _remember(self) -> None:
        now = self._clock()
        self._history.append((now, self._rect()))
        self._history = [h for h in self._history if now - h[0] <= 5.0][-20:]

    def _fills_a_screen(self, width, height) -> bool:
        return any(
            abs(width - sw) <= _MAC_FILL_SLACK_W
            and abs(height - sh) <= _MAC_FILL_SLACK_H
            for _sx, _sy, sw, sh in self._screens
        )

    def on_moved(self, x, y) -> None:
        if self.maximized or self.minimized or self._filling:
            return
        if x is None or y is None or x <= _MINIMIZED_PARK or y <= _MINIMIZED_PARK:
            return
        self._remember()
        self.x, self.y = int(x), int(y)

    def on_resized(self, width, height) -> None:
        if self.maximized or self.minimized or not width or not height:
            return
        if self._mac:
            if self._fills_a_screen(width, height):
                # A zoom to the screen: drop the moves it fired just before.
                self._roll_back_settle()
                self._filling = True
                return
            self._filling = False
        self._remember()
        self.width, self.height = int(width), int(height)

    def _roll_back_settle(self) -> None:
        now = self._clock()
        recent = [h for h in self._history if now - h[0] <= self.MAXIMIZE_SETTLE]
        if recent:
            self.x, self.y, self.width, self.height = recent[0][1]
        self._history = []

    def on_maximized(self) -> None:
        self._roll_back_settle()
        self.maximized = True
        self.minimized = False

    def on_minimized(self) -> None:
        self._roll_back_settle()
        self.minimized = True

    def on_restored(self) -> None:
        # Restored from minimized keeps the maximized flag; restored from
        # maximized clears it (the move/resize events that follow refill the
        # normal rectangle).
        if self.minimized:
            self.minimized = False
        else:
            self.maximized = False

    def geometry(self) -> dict:
        return {
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "maximized": self.maximized,
        }


def _connected_screens(webview) -> list[tuple[int, int, int, int]]:
    try:
        return [(s.x, s.y, s.width, s.height) for s in webview.screens]
    except Exception as exc:  # backend without screen support
        print(f"Could not list screens: {exc}")
        return []


def _mac_top_left_screens(screens) -> list[tuple]:
    """macOS: pywebview lists each screen with its Cocoa origin -- measured
    up from the bottom of the primary (menu-bar) screen, which comes first --
    but places a window by its top-left corner measured down from the top of
    that primary screen. Turn each (x, y, width, height) into the second
    convention so the saved position is checked against the screens in the
    same coordinates it is restored in. A screen above or below the primary
    one then lands where the window really goes (#763)."""
    screens = list(screens or ())
    if not screens:
        return []
    primary_height = screens[0][3]
    return [(x, primary_height - y - h, w, h) for x, y, w, h in screens]


def _mac_moved_position(origin_x, origin_y, height, primary_height) -> tuple:
    """macOS: a window frame's bottom-left Cocoa origin as the top-left corner
    measured down from the top of the primary screen -- what pywebview's
    move() takes, so a saved position opens exactly where it was."""
    return origin_x, primary_height - height - origin_y


def install_mac_window_move_guard() -> bool:
    """On a Mac, replace pywebview's window-moved callback with one that
    cannot fail (#763).

    pywebview 6.2.1's ``windowDidMove_`` reads ``window.screen().frame()``.
    AppKit's ``screen`` is nil whenever the window is on no screen -- ordered
    out, or with its frame in a gap between two displays -- and the
    AttributeError from ``None.frame`` comes out of webview.start(): at
    startup for a frame on no screen, and in the field on every quit after
    the window opened at a saved position. Its y also mixed the window's own screen height with a
    global origin, so on a secondary display of a different height the saved
    position did not come back where it was. This one measures against the
    primary screen (which exists while any display is connected), the same
    reference pywebview's move() restores with, and never raises into
    AppKit. Returns whether it was installed."""
    if sys.platform != "darwin":
        return False
    try:
        import AppKit
        from webview.platforms.cocoa import BrowserView
    except Exception:
        return False
    if getattr(BrowserView, "_slowbooks_move_guard", False):
        return True

    def windowDidMove_(self, notification):
        try:
            i = BrowserView.get_instance("window", notification.object())
            screens = AppKit.NSScreen.screens()
            if not i or not screens or i.window is None:
                return
            frame = i.window.frame()
            x, y = _mac_moved_position(
                frame.origin.x,
                frame.origin.y,
                frame.size.height,
                screens[0].frame().size.height,
            )
            i.pywebview_window.events.moved.set(x, y)
        except Exception as exc:
            print(f"Window move not tracked: {exc}")

    BrowserView.WindowDelegate.windowDidMove_ = windowDidMove_
    BrowserView._slowbooks_move_guard = True
    return True


def _watch_window_opened(window, session: dict) -> None:
    """Note when the native window has opened (pywebview's shown or loaded
    event), so an error after that is not taken for a failed start (#763)."""

    def opened(*_args):
        session["opened"] = True

    window.events.shown += opened
    window.events.loaded += opened


def _windows_display_scale() -> float:
    """The factor pywebview multiplies the window's size and position by on
    Windows: 1.25 at 125% display scaling. It asks GetDpiForWindow, which in
    a process that is system DPI aware, as pywebview makes this one, answers
    the system DPI read here.

    Makes the process DPI aware first, the call pywebview itself makes when
    the window opens. Without it Windows reports the screens, listed before
    then, already divided by the scale, or not, depending on what ran before.
    Call it before anything asks about the screens. 1.0 when it cannot be
    read. Windows only; never raises."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        user32.SetProcessDPIAware()
        dpi = int(user32.GetDpiForSystem())
        return dpi / 96 if dpi > 0 else 1.0
    except Exception as exc:
        print(f"Could not read the display scaling: {exc}")
        return 1.0


def _windows_work_areas(screens) -> list[tuple]:
    """Each (x, y, width, height) screen followed by its work area -- the
    monitor less the taskbar -- from MonitorFromPoint/GetMonitorInfoW. A
    screen whose work area cannot be read, or does not sit inside it, keeps
    the whole screen. Windows only; never raises."""
    try:
        import ctypes
        from ctypes import wintypes

        class _MonitorInfo(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
            ]

        user32 = ctypes.windll.user32
        user32.MonitorFromPoint.restype = wintypes.HMONITOR
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        user32.GetMonitorInfoW.argtypes = [
            wintypes.HMONITOR,
            ctypes.POINTER(_MonitorInfo),
        ]
    except Exception as exc:
        print(f"Could not read the screen work areas: {exc}")
        return list(screens)
    monitor_defaulttonull = 0
    result = []
    for sx, sy, sw, sh in screens:
        work = (sx, sy, sw, sh)
        try:
            centre = wintypes.POINT(int(sx + sw // 2), int(sy + sh // 2))
            monitor = user32.MonitorFromPoint(centre, monitor_defaulttonull)
            info = _MonitorInfo()
            info.cbSize = ctypes.sizeof(_MonitorInfo)
            if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                r = info.rcWork
                wx, wy, ww, wh = r.left, r.top, r.right - r.left, r.bottom - r.top
                inside = (
                    sx <= wx and sy <= wy and wx + ww <= sx + sw and wy + wh <= sy + sh
                )
                if ww > 0 and wh > 0 and inside:
                    work = (wx, wy, ww, wh)
        except Exception as exc:
            print(f"Could not read a screen's work area: {exc}")
        result.append((sx, sy, sw, sh) + work)
    return result


def _track_window_geometry(window, tracker: WindowGeometryTracker, path: Path):
    events = window.events
    events.moved += lambda x, y: tracker.on_moved(x, y)
    events.resized += lambda width, height: tracker.on_resized(width, height)
    events.maximized += lambda: tracker.on_maximized()
    events.minimized += lambda: tracker.on_minimized()
    events.restored += lambda: tracker.on_restored()
    events.closing += lambda: (save_window_geometry(tracker.geometry(), path), None)[1]


def _close_document_windows(main) -> None:
    """Close every window but the main one. A saved PDF, a W-2, a pay stub
    and a printed page each open a window of their own, and the window loop
    runs until the last window closes: with one of them left open, closing
    the main window left the app running with no window to come back to, and
    the next start answered "already running" (2.33.3 round 2, N2-1)."""
    import webview

    for other in list(getattr(webview, "windows", None) or ()):
        if other is main:
            continue
        try:
            other.destroy()
        except Exception as exc:  # one that is already closing
            print(f"A document window did not close with the main window: {exc!r}")


def _close_documents_with(main) -> None:
    """When the main window has closed, its document windows close too."""
    main.events.closed += lambda: _close_document_windows(main)


def run_window(port: int, log_fh=None) -> int:
    # Before anything loads pywebview's .NET backend (listing the screens
    # below does): a portable copy extracted from a downloaded .zip.
    # Never stops the start: on any failure the message below still applies.
    try:
        unblock_portable_copy()
    except Exception as exc:
        print(f"Could not check the download mark: {exc!r}")
    try:
        import webview
    except ImportError:
        msg = (
            "pywebview is not installed. Install it with:\n"
            "    pip install -r requirements-desktop.txt\n"
            "or start without a native window:\n"
            "    python desktop_launcher.py --no-window"
        )
        print(msg)
        _show_error_box(msg)
        return 1

    status, version = _webview2_status()
    if sys.platform == "win32":
        # one line in launcher.log, for whoever reads it next
        print(f"WebView2 runtime: {version or 'none'} (needs {MIN_WEBVIEW2} or later)")
    if status == "missing":
        return _run_without_webview2(port, log_fh)
    if status == "old":
        return _run_without_webview2(port, log_fh, _old_webview2_message(version))

    # pywebview CANCELS downloads by default -- without this, saving a PDF,
    # a CSV export, or a backup from inside the app silently does nothing.
    # With it, WebView2 shows a normal "Save As" dialog.
    webview.settings["ALLOW_DOWNLOADS"] = True

    # pywebview defaults to private_mode=True, which partitions cookie
    # storage: the session cookie never reached the second native window
    # (print preview / PDF -> "Not authenticated") or WebView2's download
    # requests (CSV export -> "Needs authorization"). A persistent shared
    # profile under our data dir fixes both, and logins now survive app
    # restarts as a bonus.
    storage_dir = get_data_dir() / "webview"
    storage_dir.mkdir(parents=True, exist_ok=True)
    from app import __version__ as app_version

    _purge_stale_webview_cache(storage_dir, app_version)

    # Open where it was closed last time (#681), clamped to today's screens.
    geometry_path = window_geometry_path()
    scale = _windows_display_scale() if sys.platform == "win32" else 1.0
    screens = _connected_screens(webview)
    if sys.platform == "darwin":
        screens = _mac_top_left_screens(screens)
        install_mac_window_move_guard()
    # Clamp to the work area, clear of the taskbar, where Windows reports one.
    # Both are in physical pixels there and the window's size is not (#1704).
    placement = screens
    if sys.platform == "win32":
        placement = _logical_screens(_windows_work_areas(screens), scale)
    geometry = restore_window_geometry(load_window_geometry(geometry_path), placement)
    api = PickerApi(port, log_fh)
    # A computer that serves the office (#1961): the books in use are the
    # server's, so the window opens on that, not on this account's copies.
    first_page = PICKER_HTML
    try:
        kind = _first_page_kind()
        if kind == "office":
            first_page = OFFICE_HOST_HTML
            print("This computer serves the office: the window says so.")
        elif kind == "waiting":
            # marked as serving and the served books do not answer: say so,
            # and open none of this account's own copies by itself
            first_page = OFFICE_WAITING_HTML
            api._auto_open = False
            print("This computer serves the office, which is not answering yet.")
    except Exception as exc:
        print(f"Could not ask whether this computer serves the office: {exc!r}")
    api._window = webview.create_window(
        WINDOW_TITLE,
        html=first_page,
        js_api=api,
        width=geometry["width"],
        height=geometry["height"],
        x=geometry["x"],
        y=geometry["y"],
        maximized=geometry["maximized"],
        # below 900x600 only where the screen's work area is
        min_size=(
            min(MIN_WINDOW_SIZE[0], geometry["width"]),
            min(MIN_WINDOW_SIZE[1], geometry["height"]),
        ),
        zoomable=True,
        # pywebview's default (False) puts body { user-select: none } on every
        # page, so no figure, name or sentence could be selected or copied
        # (W-209); never chosen, only never changed. The app's own CSS keeps
        # the chrome (sidebar, top bar, buttons, headings of columns) from
        # selecting instead (style.css, "What can be selected").
        text_select=True,
    )
    geometry_tracker = WindowGeometryTracker(geometry, screens=screens)
    try:
        _track_window_geometry(api._window, geometry_tracker, geometry_path)
    except Exception as exc:  # an older pywebview without these events
        print(f"Window position will not be remembered: {exc}")
    session = {"opened": False}
    try:
        _watch_window_opened(api._window, session)
    except Exception:
        pass  # without the events every error reads as a failed start
    try:
        _close_documents_with(api._window)
    except Exception as exc:  # an older pywebview without the event
        print(f"Document windows will not close with the main window: {exc}")
    try:
        # Require the WebView2 (Chromium) renderer on Windows. Without this,
        # pywebview silently falls back to the legacy IE/MSHTML control on
        # machines missing the WebView2 runtime -- where neither the app's
        # JavaScript nor pywebview's own js_api bridge works (field-observed
        # as endless "SyncRoot ... maximum recursion depth exceeded" spam and
        # picker buttons that do nothing). Better to fail with instructions.
        gui = "edgechromium" if sys.platform == "win32" else None
        # Blocks until the window is closed. private_mode/storage_path:
        # see the comment above where storage_dir is created.
        install_win_context_menu()
        install_mac_print_panel()
        install_mac_window_menu()
        webview.start(gui=gui, private_mode=False, storage_path=str(storage_dir))
        # Clean exit: save again in case the closing event never fired.
        save_window_geometry(geometry_tracker.geometry(), geometry_path)
    except Exception as exc:
        if session["opened"]:
            # The window was up and the books were in use: this came from the
            # native backend while the window closed (#763), not a failed
            # start. The server stops below as on any close.
            save_window_geometry(geometry_tracker.geometry(), geometry_path)
            print(
                "The window closed with an error from the native backend: "
                f"{exc!r}; the window position was saved."
            )
            return 0
        if FROZEN and sys.platform == "win32" and _still_marked():
            msg = (
                f"Could not open the native window: {exc}\n\n"
                f"{_blocked_download_message()}"
            )
            print(msg)
            _show_error_box(msg)
            return 1
        if sys.platform == "win32":
            guidance = (
                "This usually means the Microsoft WebView2 runtime is missing "
                "or out of date.\n"
                "Install it from:\n"
                "    https://developer.microsoft.com/microsoft-edge/webview2/"
            )
        elif sys.platform == "darwin":
            guidance = (
                "The macOS Cocoa/WebKit window could not start. The launcher "
                "log has the error from the native window code."
            )
        else:
            guidance = "The native webview backend could not start."
        msg = (
            f"Could not open the native window: {exc}\n"
            f"{guidance}\n"
            "You can also start without a native window:\n"
            "    python desktop_launcher.py --no-window"
        )
        print(msg)
        _show_error_box(msg)
        return 1
    finally:
        api._stop_for_close()
    return 0


# ---------------------------------------------------------------------------
# Headless mode (--no-window): for scripting and debugging
# ---------------------------------------------------------------------------


def _lan_addresses() -> list[str]:
    """Best-effort list of this machine's reachable names/IPs for the
    'your team connects at ...' banner. Never raises."""
    import socket

    seen: list[str] = []
    try:
        hostname = socket.gethostname()
        if hostname:
            seen.append(hostname)
    except OSError:
        pass
    try:
        # UDP "connect" to a public address picks the primary interface
        # without sending a packet.
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and ip not in seen:
                seen.append(ip)
        finally:
            s.close()
    except OSError:
        pass
    return seen


def _migrate_other_companies(
    started: str, output=None, keys: dict | None = None, own_key_note: str = ""
) -> list[str]:
    """Server Edition serves every company in the list (#358): bring each
    one besides the company it starts for up to this version first, the
    way launch_company() does that one. A company that cannot be (no key
    for an encrypted file, a failed migration) is named and skipped; the
    server refuses to open it until it is. Returns the files skipped."""
    from app.services import company_file, company_service

    skipped = []
    for entry in company_service.manifest_list_companies():
        filename = entry["file"]
        if filename == started:
            continue
        db_path = company_service.company_db_path(filename)
        if db_path is None or not db_path.exists():
            continue
        key = None
        if company_file.is_encrypted_file(db_path):
            # the window on a firm's install: a key someone unlocked the
            # company with at this window, during this run
            key = (keys or {}).get(filename) or company_file.install_key()
            if key is None:
                if own_key_note:
                    print("NOTE: " + own_key_note.format(file=filename))
                else:
                    print(
                        f"WARNING: {filename} is encrypted under a key of its own "
                        "and is not served; set COMPANY_FILE_ENCRYPTION_SECRET to serve it."
                    )
                skipped.append(filename)
                continue
            try:
                company_file.verify_key(db_path, key)
            except company_file.CompanyFileLocked:
                print(f"WARNING: {filename} is not opened by the key in hand.")
                skipped.append(filename)
                continue
        from app.services import migration_floor

        refused = migration_floor.file_refusal(db_path, key)
        if refused:  # from before 2.29.0 (#769) or a newer build's (W-186)
            print(f"WARNING: {filename} is not served. {refused}")
            skipped.append(filename)
            continue
        try:
            migrate("sqlite:///" + db_path.as_posix(), output=output, key=key)
        except Exception as exc:  # one company must not stop the others
            print(
                f"WARNING: could not bring {filename} up to date ({exc}); "
                "it is not served until it is."
            )
            skipped.append(filename)
    return skipped


def _start_default_company(
    port: int, bind_host: str = "127.0.0.1", output=None
) -> subprocess.Popen | None:
    """Open the last-used company (or the first, or a new one) and start
    the server for it. None, with the reason printed, if that fails."""
    from app.services import company_service

    filename = company_service.get_last_opened()
    if filename is None:
        # the first company added, not the first by name (#1384)
        filename = company_service.first_listed_file()
        if filename is None:
            print("No companies yet -- creating 'My Company'.")
            result = company_service.manifest_create_company("My Company")
            if not result["success"]:
                print(f"ERROR: {result['error']}")
                return None
            filename = result["file"]

    # every company the server will serve (#358); not while another server
    # has them open (launch_company says so below)
    if bind_host != "127.0.0.1" and not _server_already_running(port):
        _migrate_other_companies(filename, output=output)

    print(f"Opening company file: {filename}")
    try:
        return launch_company(
            filename, port, bind_host=bind_host, persist=False, output=output
        )
    except LockedCompany:
        from app.services import company_keyring

        print(f"ERROR: {company_keyring.HEADLESS_MESSAGE}")
        return None
    except (ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}")
        return None


def run_headless(port: int, bind_host: str = "127.0.0.1") -> int:
    proc = _start_default_company(port, bind_host)
    if proc is None:
        return 1

    if bind_host == "127.0.0.1":
        print(f"SlowBooks Pro is running at http://127.0.0.1:{port}")
    else:
        _announce_serve_lan(port)
    print("Press Ctrl+C to stop.")
    try:
        proc.wait()
    except KeyboardInterrupt:
        pass
    finally:
        stop_server(proc)
    return 0


def _close_backup_before_exit() -> None:
    """The launcher is gone without asking (Command-Q, End task, a crash):
    the backup at close is made here before the server exits (#1538), once,
    and never stops the exit."""
    started = time.monotonic()
    results = None
    try:
        from app.services import close_backup

        results = close_backup.run_at_close()
    except Exception:
        pass
    # Its line in launcher.log, which the launcher is not there to write,
    # and everything this server has said so far: os._exit comes next and
    # writes out nothing by itself, so these lines were lost (#1735).
    try:
        for line in close_backup_lines(
            results,
            time.monotonic() - started,
            "by the server, after the window's process had gone",
        ):
            print(line)
    except Exception:
        pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass


def _watch_parent(parent_pid: int, poll_seconds: float = 2.0) -> None:
    """Daemon thread: exit this server process when its launcher dies.

    Issue #52: on macOS, Command-Q terminates the parent app process
    without unwinding Python cleanup, orphaning the --_serve child on
    the port (invisible server, "already running" on relaunch). The
    child watching its parent fixes every abnormal-parent-death path —
    including launcher crashes — with one mechanism.

    Server Edition is preserved BY DESIGN, not by accident: in
    --serve-lan / scheduled-task mode the launcher parent stays alive
    holding proc.wait(), so the watcher never fires and the server runs
    perpetually.

    POSIX (macOS + Linux) polls the parent: signal 0 and getppid. Windows
    (2.22.3 gate, W-7) holds a handle on the parent process and waits on
    it: WaitForSingleObject returns when the launcher is gone however it
    went — Task Manager's End task, a crash, TerminateProcess — which the
    window-close cleanup never saw, so the server sat on its port and the
    next launch was refused as "already running". The handle pins the
    process object, so a reused pid cannot fool it.

    (Deliberate "keep serving after the window closes" is a designed
    v2.6 feature — tray indicator + relaunch adoption — not an accident
    of orphaning.)
    """
    import threading
    import time as _t

    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        SYNCHRONIZE = 0x00100000
        INFINITE = 0xFFFFFFFF
        k32 = ctypes.windll.kernel32
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.WaitForSingleObject.restype = wintypes.DWORD
        k32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        handle = k32.OpenProcess(SYNCHRONIZE, False, int(parent_pid))
        if not handle:
            return  # no such process, or no right to wait on it: serve as before

        def _wait():
            k32.WaitForSingleObject(handle, INFINITE)
            _close_backup_before_exit()
            os._exit(0)  # parent gone: take the port down with us

        threading.Thread(target=_wait, daemon=True, name="parent-watch").start()
        return

    def _poll():
        while True:
            _t.sleep(poll_seconds)
            try:
                os.kill(parent_pid, 0)  # signal 0 = existence check
            except OSError:
                _close_backup_before_exit()
                os._exit(0)  # parent gone: take the port down with us
            if os.getppid() != parent_pid:
                _close_backup_before_exit()
                os._exit(0)  # reparented (launchd/init adopted us)

    threading.Thread(target=_poll, daemon=True, name="parent-watch").start()


def _win32_dlls():
    """The three Windows DLLs the timer code needs; a seam for tests."""
    import ctypes

    return ctypes.windll.winmm, ctypes.windll.kernel32, ctypes.windll.ntdll


def _timer_resolution_ms(ntdll) -> float | None:
    """The current system timer resolution, from NtQueryTimerResolution
    (100-ns units), or None if it cannot be read."""
    import ctypes

    # ULONG is 32 bits on Windows; c_uint32 says so on every platform
    lo, hi, cur = ctypes.c_uint32(), ctypes.c_uint32(), ctypes.c_uint32()
    try:
        if (
            ntdll.NtQueryTimerResolution(
                ctypes.byref(lo), ctypes.byref(hi), ctypes.byref(cur)
            )
            != 0
        ):
            return None
    except Exception:
        return None
    return cur.value / 10_000


def raise_timer_resolution(period_ms: int = 1):
    """Windows: serve with a 1 ms timer instead of the 15.625 ms default.

    Issue #107 (skytech, 2.9.3 gate): about half of all requests on Windows
    waited exactly one scheduler tick — a trivial /health cost the same as
    a full invoice write, and the histogram had a second peak on 15.625 ms.
    A request bounces between the event loop and a worker thread (every
    sync route, every SQLite call that releases the GIL), and each hand-off
    is a timed wait that Windows rounds up to the tick. timeBeginPeriod(1)
    is the documented fix and is what browsers do while active.

    Two things the docs say that matter here. Since Windows 10 2004 the
    request is per-process, so it has to be made in THIS process — the
    server child — not the launcher. And Windows 11 ignores the request
    from a process with no visible window unless it opts out with
    SetProcessInformation, which is exactly what a --_serve child is.

    Returns a function that undoes it (timeEndPeriod must be matched).
    The log line names the resolution before and after, so a gate can
    confirm the request took effect rather than assume it.

    OFF unless SLOWBOOKS_TIMER_RESOLUTION_MS is set. On the 2.13.0 gate
    skytech put a Windows 11 box back at the true 15.625 ms default and
    measured the UNFIXED build: median 1.8 ms, zero samples in the tick
    band. The 2.9.3 symptom does not reproduce there, and a 1 ms timer
    in a background process is a power cost — so it is not imposed on
    every install for a benefit nobody has measured. Set the variable to
    1 and the log line says whether the request took; that is the
    instrument for anyone who does see the tick.
    """
    if sys.platform != "win32":
        return lambda: None
    requested = os.environ.get("SLOWBOOKS_TIMER_RESOLUTION_MS", "").strip()
    if not requested:
        print(
            "timer resolution: left at the system default "
            "(set SLOWBOOKS_TIMER_RESOLUTION_MS=1 to request 1 ms)"
        )
        return lambda: None
    try:
        period_ms = max(1, int(requested))
    except ValueError:
        print(
            f"timer resolution: SLOWBOOKS_TIMER_RESOLUTION_MS={requested!r} is not a number"
        )
        return lambda: None
    try:
        import ctypes

        winmm, kernel32, ntdll = _win32_dlls()
    except Exception:
        return lambda: None

    before = _timer_resolution_ms(ntdll)
    try:
        # PROCESS_POWER_THROTTLING_STATE { Version=1, ControlMask, StateMask }
        # ControlMask selects IGNORE_TIMER_RESOLUTION (0x4); StateMask 0
        # turns that throttling OFF — "always honor timer resolution
        # requests", per the SetProcessInformation reference. Fails
        # harmlessly (returns 0) on Windows 10, which has no such throttle.
        class _PowerThrottling(ctypes.Structure):
            _fields_ = [
                ("Version", ctypes.c_uint32),
                ("ControlMask", ctypes.c_uint32),
                ("StateMask", ctypes.c_uint32),
            ]

        state = _PowerThrottling(1, 0x4, 0)
        kernel32.SetProcessInformation(
            kernel32.GetCurrentProcess(),
            4,  # ProcessPowerThrottling
            ctypes.byref(state),
            ctypes.sizeof(state),
        )
    except Exception:
        pass

    try:
        if winmm.timeBeginPeriod(period_ms) != 0:  # TIMERR_NOCANDO
            print(f"timer resolution: request for {period_ms} ms refused")
            return lambda: None
    except Exception:
        return lambda: None

    after = _timer_resolution_ms(ntdll)
    fmt = lambda v: "unknown" if v is None else f"{v:.3f} ms"  # noqa: E731
    print(f"timer resolution: was {fmt(before)}, now {fmt(after)}")

    def undo():
        try:
            winmm.timeEndPeriod(period_ms)
        except Exception:
            pass

    return undo


def _serve() -> int:
    """Internal: run the uvicorn server in this process. start_server()
    launches every server child this way: the frozen build re-execs the
    bundled exe with --_serve (it has no interpreter for `-m uvicorn`), and
    a source run re-runs this script with it, so both get the parent
    watcher. All configuration (DATABASE_URL, APP_PORT, SLOWBOOKS_*)
    arrives via the environment from _server_env()."""
    import uvicorn

    _watch_parent(os.getppid())

    # Import the app OURSELVES rather than passing "app.main:app": when the
    # import fails, uvicorn's string loader reports only "Could not import
    # module" and hides the actual traceback.
    try:
        import app.main
    except BaseException:
        import traceback

        traceback.print_exc(file=sys.stderr)
        raise

    from app.services import server_log

    port = int(os.environ.get("APP_PORT", "3001"))
    host = os.environ.get("APP_HOST", "127.0.0.1")
    server_log.explain_a_port_in_use(port, _server_already_running)
    restore_timer = raise_timer_resolution()
    try:
        uvicorn.run(
            server_log.QuietDisconnects(app.main.app),
            host=host,
            port=port,
            use_colors=False,
        )
    finally:
        restore_timer()
    return 0


def _smoke_build_identity() -> bool:
    """Print ``smoke: version <version>+<sha>``. A frozen bundle with no
    commit baked in fails: two builds of one release could not be told
    apart in the field (#816). A source run may have none."""
    from app import build_info

    sha = build_info.build_sha()
    print(f"smoke: version {build_info.version_string(sha=sha or '')}")
    if getattr(sys, "frozen", False) and not sha:
        print("smoke: FAIL the bundle carries no build commit (app/BUILD_SHA)")
        return False
    return True


def _smoke_modules() -> bool:
    """Print ``smoke: modules <found> of <listed>``. A frozen bundle must
    carry every module of the app the build listed (app/BUILD_MODULES): one
    reached only by name is left out without a word otherwise, and the
    bundle still starts (2.33.2 gate, W1-1). A source run has no list."""
    from app import build_info

    listed = build_info.baked_modules()
    if listed is None:
        if getattr(sys, "frozen", False):
            print("smoke: FAIL the bundle carries no module list (app/BUILD_MODULES)")
            return False
        print("smoke: modules not listed (a source run)")
        return True
    missing = build_info.missing_modules(listed)
    print(f"smoke: modules {len(listed) - len(missing)} of {len(listed)}")
    if missing:
        print("smoke: FAIL the bundle is missing " + ", ".join(missing[:20]))
        return False
    return True


def run_smoke_test(port: int = 3999) -> int:
    """Headless self-test for CI: prove the frozen bundle can prepare an
    environment, create + migrate a company database, serve the app, and —
    the riskiest part on Windows — render a PDF through WeasyPrint's
    bundled Pango/GObject DLLs. Exit code is the verdict."""
    import logging

    # Service-layer failures are logger.exception'd and swallowed into
    # generic user-facing errors; in a smoke test we want the traceback.
    logging.basicConfig(level=logging.INFO, stream=sys.stdout, force=True)

    if sys.platform == "darwin":
        print("smoke: importing the Cocoa webview backend...")
        import webview.platforms.cocoa  # noqa: F401

    prepare_env()
    os.environ["SLOWBOOKS_DATA_DIR"] = str(get_data_dir())

    # Build identity (#816): the workflows read this line and refuse a bundle
    # that does not say which commit it is; About and Contact support show
    # the same string.
    if not _smoke_build_identity():
        return 1
    # Every module of the app is in the bundle (2.33.2 gate, W1-1), and the
    # one that was left out answers: the state registers of local payroll
    # taxes, which Local Taxes reads before it can add a jurisdiction.
    if not _smoke_modules():
        return 1
    from app.services import local_tax_register

    registers = local_tax_register.registers()
    print(
        "smoke: local tax registers "
        + ", ".join(f"{r['state']} {r['year']}" for r in registers)
    )
    if not registers:
        print("smoke: FAIL the bundle carries no local tax register")
        return 1

    from app.services import company_service

    print("smoke: creating company...")
    result = company_service.manifest_create_company("Smoke Test Co")
    if result["success"]:
        filename = result["file"]
    else:
        existing = company_service.manifest_list_companies()
        if not existing:
            print(f"smoke: FAIL create_company: {result.get('error')}")
            return 1
        filename = existing[0]["file"]

    print("smoke: launching server...")
    # Pipe the server child's output into our own (the log file when
    # frozen) — a crashing uvicorn child is otherwise completely silent.
    child_out = sys.stdout if hasattr(sys.stdout, "fileno") else None
    proc = launch_company(filename, port, output=child_out, persist=False)
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/health", timeout=5
        ) as resp:
            if resp.status != 200:
                print(f"smoke: FAIL /health returned {resp.status}")
                return 1
    finally:
        stop_server(proc)

    print("smoke: rendering a PDF via WeasyPrint...")
    import weasyprint

    pdf = weasyprint.HTML(
        string="<h1>SlowBooks Pro</h1><p>PDF rendering works.</p>"
    ).write_pdf()
    if not pdf or not pdf.startswith(b"%PDF"):
        print("smoke: FAIL WeasyPrint did not produce a PDF")
        return 1

    # Emailed pay stubs (#1950) lock a PDF with AES-256 through pypdf, which
    # is imported lazily (app/services/pdf_lock.py) and takes its AES from
    # the cryptography package. Without that pypdf imports fine and fails
    # only when asked to encrypt, so prove the whole path in the bundle:
    # lock the page just rendered and open it again.
    print("smoke: locking the PDF with AES-256 and opening it again...")
    import io
    import secrets

    from app.services import pdf_lock

    word = secrets.token_urlsafe(12)
    try:
        locked = pdf_lock.lock_pdf(pdf, word)
        import pypdf

        reader = pypdf.PdfReader(io.BytesIO(locked))
        opened = reader.is_encrypted and reader.decrypt(word) and len(reader.pages)
    except Exception as exc:
        print(f"smoke: FAIL the PDF lock is not in the bundle ({type(exc).__name__})")
        return 1
    if not opened:
        print("smoke: FAIL the locked PDF did not open with its password")
        return 1

    # The platform-native OCR engine rides in the frozen bundle as hidden
    # imports (pyobjc Vision / winrt). Nothing else in this smoke test
    # touches OCR, so prove the bridge survived freezing here — on macOS
    # Vision ships with the OS and must be the selected engine; on Windows
    # the CI runner may lack OCR language packs, so only report.
    print("smoke: checking the OCR engine...")
    from app.services import ocr_engines

    status = ocr_engines.engine_status(None)
    print(
        f"smoke: ocr engine={status.get('engine')} "
        f"available={status.get('available')} version={status.get('version')}"
    )
    if sys.platform == "darwin" and status.get("engine") != "vision":
        print("smoke: FAIL Apple Vision is not the selected engine in the bundle")
        return 1

    # Point 1 of #290: the encrypted-file driver rides in the bundle. The
    # module is imported lazily (app/services/company_file.py), so prove
    # PyInstaller collected it by reading SQLCipher's version through it,
    # then write one encrypted scratch file and read it back.
    print("smoke: reading the SQLCipher version through the bundled module...")
    from app.services import company_file

    cipher = company_file.cipher_version()
    if not cipher:
        print("smoke: FAIL sqlcipher3 is not in the bundle")
        return 1
    print(f"smoke: sqlcipher {cipher}")
    scratch = get_data_dir() / "smoke-cipher.db"
    scratch.unlink(missing_ok=True)
    key = os.urandom(company_file.KEY_BYTES)
    conn = company_file.connect_raw(scratch, key)
    conn.execute("CREATE TABLE t (x)")
    conn.execute("INSERT INTO t VALUES (1)")
    conn.commit()
    conn.close()
    if not company_file.is_encrypted_file(scratch):
        print("smoke: FAIL the scratch file is not encrypted on disk")
        return 1
    conn = company_file.connect_raw(scratch, key)
    row = conn.execute("SELECT x FROM t").fetchone()
    conn.close()
    scratch.unlink(missing_ok=True)
    if row != (1,):
        print("smoke: FAIL the encrypted scratch file did not read back")
        return 1

    # NEW-265: outbound HTTPS with Python's default context (the relay, the
    # currency rate) finds certificate authorities in the bundle
    if sys.platform == "darwin":
        from app.tls_trust import default_context_has_cas

        print(f"smoke: SSL_CERT_FILE={os.environ.get('SSL_CERT_FILE', '')}")
        if not default_context_has_cas():
            print("smoke: FAIL a default TLS context loads no certificate authority")
            return 1

    print("smoke: PASS")
    return 0


def _repair_schema(argv) -> int:
    """`SlowBooksPro --_repair-schema --database-url <url> [--dry-run]`.

    Runs the repair in-process so it works from a frozen bundle, where a
    separate interpreter is neither present nor able to import `app`.
    """
    url = None
    for i, a in enumerate(argv):
        if a == "--database-url" and i + 1 < len(argv):
            url = argv[i + 1]
        elif a.startswith("--database-url="):
            url = a.split("=", 1)[1]
    if not url:
        print(
            "usage: SlowBooksPro --_repair-schema --database-url <url> [--dry-run]",
            file=sys.stderr,
        )
        return 2

    # BEFORE importing anything that touches app.config, and that is the
    # whole fix. `app/config.py` reads BASE_DIR/.env — inside the bundle when
    # frozen, not the user's data dir — so DATABASE_URL is unset, falls back
    # to the PostgreSQL default, and `app/database.py` creates its engine AT
    # MODULE SCOPE. `migrations/env.py` imports that module, so the import
    # died on psycopg2 before the migration ever looked at the URL we passed.
    #
    # The normal startup path already points DATABASE_URL at the chosen
    # company file before serving; this entry point ran before that step and
    # inherited none of it. @skytech traced it on the 2.12.1 gate, and it was
    # the FIFTH appearance of one class: an instruction the reader cannot
    # carry out. Their own first diagnosis was a cross-database hazard, which
    # they tested and withdrew — the real cause is smaller and this is it.
    os.environ["DATABASE_URL"] = url

    from app.services.schema_repair import repair

    result = repair(url, dry_run="--dry-run" in argv)
    print(f"revision before : {result.started_at}")
    print(f"revision now    : {result.now_at}")
    if result.dropped:
        print(f"dropped (empty) : {', '.join(result.dropped)}")
    print(f"result          : {'OK' if result.ok else 'FAILED'} - {result.message}")
    return 0 if result.ok else 1


# The Mac app's Window menu (#813): pywebview's menu bar has the app menu,
# View and Edit, and no Window menu, so there was no Minimize and no ⌘M.
# What a Mac app's Window menu offers, as (title, AppKit action, key);
# None is a separator.
MAC_WINDOW_MENU = (
    ("Minimize", "performMiniaturize:", "m"),
    ("Zoom", "performZoom:", ""),
    None,
    ("Bring All to Front", "arrangeInFront:", ""),
)


def _add_mac_window_menu(AppKit, main_menu, app) -> None:
    """Append the Window menu to a main menu that has none, and make it the
    app's windows menu (AppKit lists the open windows under it)."""
    for i in range(main_menu.numberOfItems()):
        if main_menu.itemAtIndex_(i).title() == "Window":
            return
    menu = AppKit.NSMenu.alloc().initWithTitle_("Window")
    for entry in MAC_WINDOW_MENU:
        if entry is None:
            menu.addItem_(AppKit.NSMenuItem.separatorItem())
        else:
            menu.addItemWithTitle_action_keyEquivalent_(*entry)
    holder = AppKit.NSMenuItem.alloc().init()
    holder.setTitle_("Window")
    holder.setSubmenu_(menu)
    main_menu.addItem_(holder)
    app.setWindowsMenu_(menu)


_WIN_EDITABLE_CONTEXT_ITEMS = frozenset(
    {
        "spellCheck",
        "spellcheck",
        "addToDictionary",
        "ignoreAll",
        "noSpellingSuggestions",
        "undo",
        "redo",
        "cut",
        "copy",
        "paste",
        "pasteAndMatchStyle",
        "delete",
        "selectAll",
    }
)
_WIN_SELECTION_CONTEXT_ITEMS = frozenset({"copy", "selectAll"})


def _is_context_menu_separator(item) -> bool:
    name = str(getattr(item, "Name", "") or "")
    kind = getattr(item, "Kind", None)
    return name == "separator" or str(kind or "").endswith("Separator") or kind == 4


def _filter_win_context_menu(args) -> bool:
    """Keep only allow-listed spelling/edit items in a WebView2 context menu.

    Returns True when at least one menu item remains visible, or False when
    the menu was suppressed (``args.Handled = True``).
    """
    target = getattr(args, "ContextMenuTarget", None)
    is_editable = bool(getattr(target, "IsEditable", False))
    has_selection = bool(getattr(target, "HasSelection", False))
    if not is_editable and not has_selection:
        args.Handled = True
        return False

    allowed = (
        _WIN_EDITABLE_CONTEXT_ITEMS if is_editable else _WIN_SELECTION_CONTEXT_ITEMS
    )
    items = getattr(args, "MenuItems", None)
    if items is None:
        args.Handled = True
        return False

    for idx in range(items.Count - 1, -1, -1):
        item = items[idx]
        if _is_context_menu_separator(item):
            continue
        name = str(getattr(item, "Name", "") or "")
        if name not in allowed:
            items.RemoveAt(idx)

    # Collapse leading, trailing, and consecutive duplicate separators.
    for idx in range(items.Count - 1, -1, -1):
        if not _is_context_menu_separator(items[idx]):
            continue
        is_trailing = idx == items.Count - 1
        prev_is_sep = idx > 0 and _is_context_menu_separator(items[idx - 1])
        if is_trailing or prev_is_sep:
            items.RemoveAt(idx)
    while items.Count > 0 and _is_context_menu_separator(items[0]):
        items.RemoveAt(0)

    if items.Count == 0:
        args.Handled = True
        return False
    return True


def install_win_context_menu() -> bool:
    """On Windows (WebView2), allow-list native spellcheck and edit commands
    when right-clicking inside editable fields or on selected text.

    pywebview disables ``AreDefaultContextMenusEnabled`` whenever ``debug=False``,
    which leaves WebView2 drawing red spelling underlines without any way to
    right-click a word for spelling suggestions or Cut/Copy/Paste. Because every
    ``webview.create_window(...)`` on Windows (the main window as well as
    secondary report, print-preview, and PDF viewer windows) instantiates
    ``EdgeChrome``, hooking ``EdgeChrome.on_webview_ready`` applies the same
    strict allow-listed menu behavior to every window while leaving DevTools and
    browser accelerator keys untouched.

    Items are kept strictly by allow-list rather than removed by block-list so
    that future WebView2 updates cannot introduce unexpected browser commands.
    """
    if sys.platform != "win32":
        return False
    try:
        from webview.platforms import edgechromium as ec
    except Exception:
        return False

    edge_cls = getattr(ec, "EdgeChrome", None)
    if edge_cls is None:
        return False
    orig_ready = getattr(edge_cls, "on_webview_ready", None)
    if orig_ready is None:
        return False
    if getattr(orig_ready, "_slowbooks_context_menu", False):
        return True

    def _on_context_menu_requested(sender, args):
        try:
            _filter_win_context_menu(args)
        except Exception:
            try:
                args.Handled = True
            except Exception:
                pass

    def _on_webview_ready(self, sender, args):
        orig_ready(self, sender, args)
        try:
            if not getattr(args, "IsSuccess", False):
                return
            core = getattr(sender, "CoreWebView2", None)
            if core is None:
                return
            core.Settings.AreDefaultContextMenusEnabled = True
            core.ContextMenuRequested += _on_context_menu_requested
        except Exception:
            pass

    _on_webview_ready._slowbooks_context_menu = True
    edge_cls.on_webview_ready = _on_webview_ready
    return True


def install_mac_window_menu() -> bool:
    """On a Mac, add a Window menu (Minimize ⌘M, Zoom, Bring All to Front)
    to the menu bar pywebview builds. pywebview rebuilds the bar when the
    window opens and when a window with its own menu takes the focus, so
    the menu is added each time it is built. pywebview 6.2's own menu items
    carry no key equivalent, so ⌘M is set here. Anything unexpected leaves
    pywebview's bar as it was. Returns whether it was installed."""
    if sys.platform != "darwin":
        return False
    try:
        import AppKit
        from webview.platforms.cocoa import BrowserView
    except Exception:
        return False
    original = getattr(BrowserView, "_recreate_menus", None)
    if original is None:
        return False
    if getattr(original, "_slowbooks", False):
        return True

    def recreate(self, user_menu):
        main_menu = original(self, user_menu)
        try:
            _add_mac_window_menu(AppKit, main_menu, BrowserView.app)
        except Exception:
            pass  # the bar pywebview built still works
        return main_menu

    recreate._slowbooks = True
    BrowserView._recreate_menus = recreate
    return True


def install_mac_print_panel() -> bool:
    """On a Mac, give a document window's print panel an orientation, a paper
    size and a scale, and start it landscape when the sheet asks (NEW-209).

    pywebview's ``BrowserView.print_webview`` prints a copy of the shared
    print info (portrait, fit to width) with the panel's default options,
    which offer no orientation; WebKit also ignores a sheet's
    ``@page { size: landscape }``. So the Budgets sheets, twelve months
    wide, printed portrait with no way to turn them. This replaces that one
    function with the same steps plus two: the page says how it wants to be
    printed with ``<html data-print-orientation="landscape">`` (read through
    the web view before the panel opens), and the panel shows Orientation,
    Paper Size and Scale for the person to change. Anything unexpected
    falls back to pywebview's own. Returns whether it was installed."""
    if sys.platform != "darwin":
        return False
    try:
        import AppKit
        import Foundation
        from webview.platforms.cocoa import BrowserView
    except Exception:
        return False
    if getattr(BrowserView.print_webview, "_slowbooks", False):
        return True
    original = BrowserView.print_webview

    def run(webview, landscape: bool) -> None:
        info = AppKit.NSPrintInfo.sharedPrintInfo().copy()
        if landscape:
            info.setOrientation_(AppKit.NSPaperOrientationLandscape)
        # the settings pywebview takes from Safari
        info.setHorizontalPagination_(AppKit.NSFitPagination)
        info.setHorizontallyCentered_(Foundation.NO)
        info.setVerticallyCentered_(Foundation.NO)
        bounds = info.imageablePageBounds()
        paper = info.paperSize()
        if Foundation.NSWidth(bounds) > paper.width:
            bounds.origin.x = 0
            bounds.size.width = paper.width
        if Foundation.NSHeight(bounds) > paper.height:
            bounds.origin.y = 0
            bounds.size.height = paper.height
        info.setBottomMargin_(Foundation.NSMinY(bounds))
        info.setTopMargin_(
            paper.height - Foundation.NSMinY(bounds) - Foundation.NSHeight(bounds)
        )
        info.setLeftMargin_(Foundation.NSMinX(bounds))
        info.setRightMargin_(
            paper.width - Foundation.NSMinX(bounds) - Foundation.NSWidth(bounds)
        )
        operation = webview._printOperationWithPrintInfo_(info)
        panel = operation.printPanel()
        panel.setOptions_(
            panel.options()
            | AppKit.NSPrintPanelShowsOrientation
            | AppKit.NSPrintPanelShowsPaperSize
            | AppKit.NSPrintPanelShowsScaling
        )
        operation.runOperationModalForWindow_delegate_didRunSelector_contextInfo_(
            webview.window(), None, None, None
        )

    def print_webview(webview):
        def asked(result, error):
            try:
                run(webview, str(result or "").strip().lower() == "landscape")
            except Exception:
                original(webview)

        try:
            webview.evaluateJavaScript_completionHandler_(
                "document.documentElement.getAttribute('data-print-orientation')||''",
                asked,
            )
        except Exception:
            original(webview)

    print_webview._slowbooks = True
    BrowserView.print_webview = staticmethod(print_webview)
    return True


def _pdf_is_landscape(document, quartz) -> bool:
    """Whether a PDFKit document's first page is wider than tall. Anything
    unexpected reads as portrait, the panel's own start."""
    try:
        page = document.pageAtIndex_(0)
        size = page.boundsForBox_(quartz.kPDFDisplayBoxMediaBox).size
        return size.width > size.height
    except Exception:
        return False


def mac_print_pdf(data: bytes, title: str) -> None:
    """Queue a PDF for the Mac's print panel (#1030): PDFKit draws its pages
    as they are, at their own size (#1040: scaled down to the printer's
    imageable area a letter page printed at about 96%, which would also
    move a pre-printed deposit slip's figures; every document keeps half an
    inch or more of margin), and the panel offers orientation, paper size and scale
    as the sheet's print does (install_mac_print_panel). AppKit works on
    the main thread alone and a js_api call arrives on another, so the
    panel is queued for the main thread and this returns at once; whatever
    goes wrong there is written to the launcher's output, never raised
    into pywebview's bridge thread."""
    import AppKit
    import Foundation
    import Quartz
    from PyObjCTools import AppHelper

    def run():
        try:
            nsdata = Foundation.NSData.dataWithBytes_length_(data, len(data))
            document = Quartz.PDFDocument.alloc().initWithData_(nsdata)
            if document is None:
                raise ValueError("PDFKit could not read the PDF")
            info = AppKit.NSPrintInfo.sharedPrintInfo().copy()
            # A landscape PDF (Profit & Loss by month) opens the panel on
            # Landscape (#1044): the shared print info is portrait, and
            # autoRotate only turned the page sideways on a portrait sheet.
            if _pdf_is_landscape(document, Quartz):
                info.setOrientation_(AppKit.NSPaperOrientationLandscape)
            operation = document.printOperationForPrintInfo_scalingMode_autoRotate_(
                info, Quartz.kPDFPrintPageScaleNone, True
            )
            operation.setJobTitle_(title or PRODUCT_NAME)
            panel = operation.printPanel()
            panel.setOptions_(
                panel.options()
                | AppKit.NSPrintPanelShowsOrientation
                | AppKit.NSPrintPanelShowsPaperSize
                | AppKit.NSPrintPanelShowsScaling
            )
            operation.runOperation()
        except Exception as exc:
            print(f"Could not print the PDF: {exc}")

    AppHelper.callAfter(run)


# ---------------------------------------------------------------------------
# One window at a time (#1712)
# ---------------------------------------------------------------------------
# The windowed app holds a lock for its data folder for as long as it runs,
# the backup at close included. The operating system lets go of it when the
# process ends, however it ends, so there is never a stale one to clean up.
# The server child, the windowless modes, --setup-only, --smoke-test and
# --_repair-schema neither take it nor look at it.

APP_LOCK_FILE = "app.lock"  # macOS and Linux; its existence means nothing
# How long a start waits for the lock: a copy just closed, or quit to open
# an updated one, may need a moment to end.
APP_LOCK_WAIT = 2.0
APP_LOCK_POLL = 0.1
ALREADY_RUNNING_TITLE = "SlowBooks Pro"
ALREADY_RUNNING_MESSAGE = (
    "SlowBooks Pro is already running. If you just closed it, it may still be "
    "saving its backup: give it a moment and try again."
)


class AppAlreadyRunning(Exception):
    """Another window of SlowBooks Pro holds this data folder."""


def _app_mutex_name(folder: str) -> str:
    """The Windows mutex for a data folder: the same for every spelling of
    its path. Local: the Windows session's own, so two people signed in to
    one PC do not block each other."""
    path = ntpath.normcase(ntpath.normpath(folder))
    digest = hashlib.sha256(path.encode("utf-8", "surrogatepass")).hexdigest()
    return f"Local\\SlowBooksPro-{digest[:32]}"


class _WindowsMutexes:
    """The three kernel32 calls, each returning Windows' own error number."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        self._ctypes = ctypes
        k32 = self._k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
        k32.OpenMutexW.restype = wintypes.HANDLE
        k32.OpenMutexW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)

    def create(self, name: str) -> tuple:
        self._ctypes.set_last_error(0)
        # no security attributes: no child process inherits the handle
        handle = self._k32.CreateMutexW(None, False, name)
        return handle, self._ctypes.get_last_error()

    def open(self, name: str) -> tuple:
        SYNCHRONIZE = 0x00100000
        self._ctypes.set_last_error(0)
        handle = self._k32.OpenMutexW(SYNCHRONIZE, False, name)
        return handle, self._ctypes.get_last_error()

    def close(self, handle) -> None:
        self._k32.CloseHandle(handle)


def _hold_mutex(name: str, mutexes):
    """Make the mutex and keep it: what lets go of it. AppAlreadyRunning if
    it was there already, OSError if Windows would not make it."""
    ERROR_ACCESS_DENIED, ERROR_ALREADY_EXISTS = 5, 183
    handle, error = mutexes.create(name)
    if handle and error != ERROR_ALREADY_EXISTS:
        return lambda: mutexes.close(handle)
    if handle:
        # Windows hands out a handle to the other copy's mutex too. Kept, it
        # would hold the name after that copy is gone.
        mutexes.close(handle)
        raise AppAlreadyRunning
    if error == ERROR_ACCESS_DENIED:
        # The other copy was started "as administrator", so this one may not
        # open its mutex; or Windows refuses to make one. Asking to open it
        # tells them apart: a name that is not there is "not found".
        other, error = mutexes.open(name)
        if other:
            mutexes.close(other)
        if other or error == ERROR_ACCESS_DENIED:
            raise AppAlreadyRunning
    raise OSError(f"Windows error {error} making the mutex")


def _hold_lock_file(path: Path):
    """Take the kernel's lock on the file: what lets go of it.
    AppAlreadyRunning if another process has it. A child process never
    inherits it (Python opens files close-on-exec)."""
    import fcntl

    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise AppAlreadyRunning from None
    except BaseException:
        os.close(fd)
        raise
    return lambda: os.close(fd)


def _hold_data_folder(folder: Path):
    """One try at the lock for a data folder, on this system."""
    if sys.platform == "win32":
        return _hold_mutex(_app_mutex_name(os.path.realpath(folder)), _WindowsMutexes())
    return _hold_lock_file(folder / APP_LOCK_FILE)


def take_app_lock(folder: Path, hold=_hold_data_folder, wait: float = APP_LOCK_WAIT):
    """Hold the data folder for this window, waiting up to ``wait`` seconds
    for a copy that is just ending. Returns what lets go of it; raises
    AppAlreadyRunning when another copy keeps it. A lock that cannot be taken
    for any other reason never keeps anyone out of their books: it is logged,
    and the app starts without one."""
    deadline = time.monotonic() + wait
    while True:
        try:
            return hold(folder)
        except AppAlreadyRunning:
            if time.monotonic() >= deadline:
                raise
        except Exception as exc:
            print(
                "WARNING: could not check for another copy of SlowBooks Pro "
                f"({exc!r}); starting anyway."
            )
            return lambda: None
        time.sleep(APP_LOCK_POLL)


def main() -> int:
    # Make every stdio write total BEFORE argparse can print anything.
    # A frozen console=False build launched with redirected stdio (any
    # pipe: `SlowBooksPro.exe --help | ...`, CI, an agent) gets whatever
    # encoding the handle reports — cp1252 on US Windows — and this
    # module docstring, which argparse prints for --help, contains
    # characters cp1252 cannot encode. print_help() then raised
    # UnicodeEncodeError; unhandled in a windowed build, the bootloader
    # parked the process on an error dialog nobody can see. Field
    # report: one such process survived ~7 hours. With errors="replace"
    # the worst case is a "?" instead of an arrow.
    # And make the encoding UTF-8, not the console codepage: a frozen
    # console=False build with piped stdio (SSH, CI, an agent) inherits
    # cp1252 on US Windows and prints "?" for every arrow and dash in
    # --help and in a fatal-startup message (2.9.0 Windows gate). A real
    # Windows console uses the wide-character API regardless of this
    # setting, so it costs nothing there.
    for _stream in (sys.stdout, sys.stderr):
        if _stream is not None:
            try:
                _stream.reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, OSError, ValueError):
                pass  # not a TextIOWrapper (test harness, log redirect)

    # Before anything can make an HTTPS connection (the relay's line, the
    # currency rate): the frozen macOS build's OpenSSL looks for its CAs in
    # the CI builder's folder; point it at the bundled certifi file instead
    # (NEW-265). The server child inherits the variable.
    try:
        from app.tls_trust import use_bundled_ca_if_needed

        use_bundled_ca_if_needed()
    except ImportError:
        pass  # a source run from elsewhere imports app later, after its path

    # Not a user flag — the frozen server child (see start_server) and
    # argparse must never meet, so handle it before parsing.
    if "--_serve" in sys.argv:
        return _serve()

    # Same reason, same shape: the repair has to run INSIDE the frozen
    # runtime, because that is the only place `app.services` is importable.
    #
    # 2.12.1 shipped scripts/repair-schema.py in the bundle and the startup
    # refusal named it — and both QA agents found that nothing on the machine
    # can execute it. `_internal/app/` holds only static and templates; the
    # Python modules live inside the executable. On Windows the printed
    # `python3` is the Microsoft Store alias stub, zero bytes.
    #
    # That was the FOURTH appearance of one class: an error telling the
    # reader to do something they cannot do. The test I added asserted the
    # named path EXISTS, which is exactly the assertion that passes while the
    # instruction still fails. It executes it now.
    if "--_repair-schema" in sys.argv:
        return _repair_schema(sys.argv)

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--setup-only",
        action="store_true",
        help="prepare .env and data directories, then exit",
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="CI self-test: create a company, boot the server, render a "
        "PDF, exit 0/1. Uses SLOWBOOKS_DATA_DIR for isolation.",
    )
    parser.add_argument(
        "--no-window",
        action="store_true",
        help="start the server and print the URL instead of opening a window",
    )
    parser.add_argument(
        "--hidden",
        action="store_true",
        help=(
            "windowless mode -- redirects all output to launcher.log and "
            "shows a popup instead of a console on fatal startup errors, "
            "since there's no visible console to print to. For live "
            "console output while troubleshooting, run from a terminal "
            "without this flag."
        ),
    )
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument(
        "--serve-lan",
        action="store_true",
        help="Server Edition mode: serve to the local network (no window). "
        "Binds 0.0.0.0 unless --bind is given.",
    )
    parser.add_argument(
        "--bind",
        default=None,
        metavar="IP",
        help="with --serve-lan: bind a specific interface instead of all",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        metavar="PATH",
        help="override the data directory (sets SLOWBOOKS_DATA_DIR). Used "
        "by the Server Edition scheduled task so books live in a "
        "machine-wide location instead of one user's profile.",
    )
    args = parser.parse_args()
    if args.data_dir:
        os.environ["SLOWBOOKS_DATA_DIR"] = str(Path(args.data_dir).resolve())
    # The startup task the Server Edition install registers is the one run
    # that serves the network from a data folder it is given (#1961): its
    # server says so in /health, and the desktop app on the same computer
    # then shows "this computer serves the office". A quick trial
    # (--serve-lan alone, this account's own books) does not, and the name
    # is never taken from the shell.
    os.environ.pop("SLOWBOOKS_OFFICE_HOST", None)
    if args.serve_lan and args.data_dir:
        os.environ["SLOWBOOKS_OFFICE_HOST"] = "1"

    # A frozen console=False exe has no console at all — always behave as
    # --hidden there so output lands in launcher.log instead of vanishing.
    hidden = args.hidden or FROZEN

    log_fh = None
    log_path = None
    if hidden:
        data_dir = get_data_dir()
        data_dir.mkdir(parents=True, exist_ok=True)
        log_path = data_dir / "launcher.log"
        try:
            log_fh = open_log_for_append(log_path)
            log_fh.write(
                f"\n==== {datetime.now().isoformat(timespec='seconds')} ====\n"
            )
            sys.stdout = log_fh
            sys.stderr = log_fh
        except OSError:
            log_fh = None  # best effort; proceed without file logging

    # The windowed app only, and before anything is written or started: two
    # copies opened together must not both prepare .env either.
    let_go = None
    if not (args.setup_only or args.smoke_test or args.serve_lan or args.no_window):
        try:
            let_go = take_app_lock(get_data_dir())
        except AppAlreadyRunning:
            print(
                "INFO: SlowBooks Pro is already running with this data folder, "
                "so this second copy closes."
            )
            _show_error_box(
                ALREADY_RUNNING_MESSAGE, title=ALREADY_RUNNING_TITLE, error=False
            )
            return 0

    try:
        prepare_env(
            server_edition=bool(args.serve_lan)
            and (args.bind or "0.0.0.0") != "127.0.0.1"
        )
        # Pin the data dir for this process and every child (uvicorn,
        # alembic), so the app's company_service resolves the same
        # location.
        os.environ["SLOWBOOKS_DATA_DIR"] = str(get_data_dir())
        _name_env_file()
        if FROZEN:
            # app.config bakes DATABASE_URL into a constant at import time
            # and app.database builds its engine from it. This launcher
            # process never uses that engine, but the modules DO get
            # imported here (company picker, in-process alembic), and the
            # Postgres fallback would import psycopg2 — which the desktop
            # bundle deliberately doesn't ship. Bind it to a scratch
            # SQLite URL BEFORE the first app import; the server child
            # gets the real company URL via _server_env().
            os.environ.setdefault(
                "DATABASE_URL",
                "sqlite:///" + (get_data_dir() / "launcher-scratch.db").as_posix(),
            )

        if args.setup_only:
            print("Setup complete.")
            return 0

        if args.smoke_test:
            # Never fall through to the generic handler below: its
            # MessageBox would block a headless CI runner forever.
            try:
                return run_smoke_test()
            except Exception:
                import traceback

                traceback.print_exc(file=sys.stdout)
                print("smoke: FAIL (unhandled exception above)")
                return 1

        port = args.port or int(get_env_value("APP_PORT") or "3001")

        if args.serve_lan:
            return run_headless(port, bind_host=args.bind or "0.0.0.0")
        # This copy is running, for the other copies' automatic update
        # step (#1991): held from here to the end of the process.
        _this_copy_is_here()
        if args.no_window:
            return run_headless(port)
        # Install updates automatically (#1991; off unless an administrator
        # turned it on): with no server running, before the window opens
        # (an update a close missed) and after it has closed.
        if _automatic_update("start"):
            return 0
        code = run_window(port, log_fh)
        _automatic_update("close")
        return code
    except Exception:
        if not hidden:
            raise  # unchanged behavior: let the traceback print normally
        import traceback

        tb = traceback.format_exc()
        if log_fh:
            log_fh.write(tb + "\n")
        # --serve-lan is Server Edition; every other path is the native app.
        deployment = "Server Edition" if args.serve_lan else "native"
        _show_error_box(
            "SlowBooks Pro hit an unexpected error and could not start.\n\n"
            f"Details were written to:\n{log_path}",
            mailto=_support_mailto(log_path, deployment),
        )
        return 1
    finally:
        if let_go is not None:
            let_go()


if __name__ == "__main__":
    sys.exit(main())
