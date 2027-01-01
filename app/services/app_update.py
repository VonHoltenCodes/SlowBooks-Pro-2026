# ============================================================================
# Install an update from inside the desktop app (#765)
#
# With Settings > Users and security > Updates > "Install updates from inside the app" on (off by
# default, an administrator's choice, the desktop app on Windows and macOS
# only), the update banner offers Update now. This module does the work:
#
#   1. read the published manifest (MANIFEST_URL) itself; the browser never
#      supplies an address, a path or a checksum
#   2. take this platform's installer address and SHA-256 from it, and accept
#      the address only over https on INSTALLER_SOURCES below
#   3. download the installer into a fresh private folder under a fixed name,
#      with a size cap, a time limit and a way to cancel; a redirect is
#      followed only to another address on INSTALLER_SOURCES, and never to
#      another release's file
#   4. verify it, every check must pass: the SHA-256 equals the manifest's;
#      on Windows the Authenticode signature is valid, chains to a trusted
#      root and its signer's subject is WINDOWS_SIGNER_SUBJECT; on macOS the
#      disk image passes Gatekeeper, is notarized and is signed by
#      MACOS_TEAM_ID, and so is the app inside it; the installer's own
#      version is not older than the manifest's, which is newer than this one
#   5. open it with a fixed argument list (the verified file's own path and
#      nothing else); the person clicks through the installer and reopens
#      SlowBooks Pro. No silent install, no relaunch, no backup step.
#
# A failure at any step deletes what was downloaded, opens nothing and says
# which check failed, with the download page as the way forward.
#
# Nothing here reads an environment variable, a setting or a request value
# for the manifest address, the allowed sources or the expected signer: they
# are the constants below, and the tests pin them.
# ============================================================================

from __future__ import annotations

import hashlib
import hmac
import json
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from urllib.parse import urljoin, urlsplit

import httpx

from app import __version__

MANIFEST_URL = "https://dl.slowbookspro.com/latest.json"

# The download page the banner has always linked to: the way forward when an
# update cannot be installed from inside the app.
DOWNLOAD_PAGE = "https://www.slowbookspro.com/#install"

# This repository's release assets, the host GitHub redirects an asset
# download to (its paths name the repository by its numeric id, 1207963651),
# and the product's own download host. (host, path prefix); https only, the
# default port, no user name in the address.
GITHUB_REPO_PATH = "/VonHoltenCodes/SlowBooks-Pro-2026/releases/download/"
GITHUB_REPO_ID = "1207963651"
INSTALLER_SOURCES: tuple[tuple[str, str], ...] = (
    ("github.com", GITHUB_REPO_PATH),
    (
        "release-assets.githubusercontent.com",
        f"/github-production-release-asset/{GITHUB_REPO_ID}/",
    ),
    (
        "objects.githubusercontent.com",
        f"/github-production-release-asset-2e65be/{GITHUB_REPO_ID}/",
    ),
    ("dl.slowbookspro.com", "/releases/"),
)
# The hosts a redirect may land on (GitHub's storage hosts); the manifest's
# own address must be one of the others, and end in this platform's name.
REDIRECT_ONLY_HOSTS = frozenset(
    {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}
)
# The release host. An automatic update (#1991), which nobody watches, takes
# its installer from the published version's own release there and nowhere
# else: the product's download host is also where the list of releases is
# published, so it is not a second, independent source.
RELEASE_HOST = "github.com"

# The installer each platform downloads, under this fixed name.
INSTALLER_NAMES = {
    "windows": "SlowBooksPro-Setup-x64.exe",
    "macos": "SlowBooksPro-macos-arm64.dmg",
}
MAC_APP_NAME = "SlowBooks Pro.app"

# Who signs the installers. Windows: the subject of the Azure Trusted Signing
# certificate (.github/workflows/windows.yml, profile easyamp-public-trust),
# as Windows writes it (CertNameToStr, X.500, most specific first); read off
# the signed SlowBooksPro-Setup-x64.exe of the v2.33.0 release. macOS: the
# Developer ID Team ID (.github/workflows/macos.yml's APPLE_TEAM_ID), read off
# the same release's DMG signature evidence (codesign -dvvv TeamIdentifier).
WINDOWS_SIGNER_SUBJECT = (
    "CN=trenton von holten, O=trenton von holten, L=Shorewood, S=il, C=US"
)
MACOS_TEAM_ID = "A98UX34Y88"

MAX_MANIFEST_BYTES = 64 * 1024
MAX_INSTALLER_BYTES = 400 * 1024 * 1024
MAX_REDIRECTS = 5
DOWNLOAD_DEADLINE_SECONDS = 20 * 60
_HTTP_TIMEOUT = httpx.Timeout(30.0, connect=15.0)
_CHUNK = 64 * 1024

_VERSION = re.compile(r"^\d{1,4}\.\d{1,4}\.\d{1,4}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")

# Which check failed, in words a person reads after "The update was not
# installed:".
CHECKS = {
    "manifest": "the list of releases could not be read",
    "version": "the version check failed",
    "address": "the installer's address is not one SlowBooks Pro downloads from",
    "download": "the download did not finish",
    "checksum": "the downloaded file's SHA-256 does not match the published one",
    "signature": "the installer's signature is not valid",
    "signer": "the installer is not signed by the SlowBooks Pro publisher",
    "gatekeeper": "macOS Gatekeeper did not accept the installer",
    "launch": "the installer could not be opened",
    "staged": "the staged installer was not the file that was verified",
}


class UpdateRefused(Exception):
    """One of the steps refused the update; ``check`` names which."""

    def __init__(self, check: str, sentence: str):
        super().__init__(sentence)
        self.check = check
        self.sentence = sentence


class Cancelled(Exception):
    pass


# ---------------------------------------------------------------------------
# Where this runs
# ---------------------------------------------------------------------------


def platform_key() -> str:
    """ "windows", "macos", or "" where an in-app update is not offered."""
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return ""


def offered(desktop: bool, server_mode: bool) -> bool:
    """The installed desktop app on Windows or macOS: not a server, not a
    Docker install, not a copy run from the source (only the installed app
    is frozen), not Linux."""
    return (
        bool(desktop)
        and not server_mode
        and bool(getattr(sys, "frozen", False))
        and platform_key() != ""
    )


def is_version(text: str) -> bool:
    return bool(_VERSION.match(text or ""))


def _parse(v: str) -> tuple:
    return tuple(int(p) for p in v.split("."))


def newer(remote: str, local: str) -> bool:
    return is_version(remote) and is_version(local) and _parse(remote) > _parse(local)


# ---------------------------------------------------------------------------
# Addresses
# ---------------------------------------------------------------------------


_NOT_OURS = "The installer's address is not one SlowBooks Pro downloads from."
_NOT_THIS_RELEASE = (
    "The installer's address is not the published version's own release."
)


def address_refusal(url: str, plat: str, *, redirect: bool = False) -> str:
    """Empty when ``url`` is an address an installer may come from, else the
    sentence that says why not. The manifest's own address must be on one of
    the release hosts and end in this platform's installer name; a redirect
    may also land on GitHub's storage host."""
    try:
        parts = urlsplit(str(url or ""))
        port = parts.port
    except ValueError:
        return "The installer's address could not be read."
    if parts.scheme != "https":
        return "The installer's address is not https."
    if parts.username or parts.password or port not in (None, 443):
        return _NOT_OURS
    host = (parts.hostname or "").lower()
    path = parts.path or ""
    if "\\" in path or "/../" in path or path.endswith("/..") or "%" in path:
        return _NOT_OURS
    for allowed_host, prefix in INSTALLER_SOURCES:
        if host != allowed_host or not path.startswith(prefix):
            continue
        if host in REDIRECT_ONLY_HOSTS:
            return "" if redirect else _NOT_OURS
        if parts.query or parts.fragment:
            return _NOT_OURS
        if path.rsplit("/", 1)[-1] != INSTALLER_NAMES.get(plat, "\0"):
            return "The installer's address does not name this computer's installer."
        return ""
    return _NOT_OURS


def release_refusal(url: str, version: str) -> str:
    """Empty when the installer's address is in the published version's own
    release: the folder that holds the file is that version's, written
    ``v2.34.5`` or ``2.34.5``, directly under the release host's folder.

    The signature and the version check say a file is one of ours and not
    older than the published one. They cannot tell a release from a release
    candidate, which is signed alike and carries the number of the release
    it is a candidate for, so the address has to."""
    try:
        parts = urlsplit(str(url or ""))
    except ValueError:
        return _NOT_THIS_RELEASE
    host = (parts.hostname or "").lower()
    path = parts.path or ""
    for allowed_host, prefix in INSTALLER_SOURCES:
        if host != allowed_host or not path.startswith(prefix):
            continue
        folder, _, name = path[len(prefix) :].partition("/")
        if folder in (f"v{version}", version) and name and "/" not in name:
            return ""
    return _NOT_THIS_RELEASE


def automatic_source_refusal(url: str, version: str) -> str:
    """Empty when ``url`` is where an automatic update (#1991) may start
    its download: the published version's own release on RELEASE_HOST."""
    try:
        host = (urlsplit(str(url or "")).hostname or "").lower()
    except ValueError:
        return _NOT_THIS_RELEASE
    if host != RELEASE_HOST:
        return (
            "An automatic update takes its installer only from the published "
            "version's own release."
        )
    return release_refusal(url, version)


def hop_refusal(url: str, plan: "Plan", hop: int) -> str:
    """Empty when the download of ``plan`` may ask ``url`` as its hop number
    ``hop`` (0 is the plan's own address). Beyond address_refusal:

    - an address on a release host is in the plan's own version's release,
      at every hop: a redirect never leads to another release's file;
    - an automatic update starts at RELEASE_HOST and is redirected only to
      that host's asset storage."""
    refusal = address_refusal(url, plan.plat, redirect=hop > 0)
    if refusal:
        return refusal
    host = (urlsplit(url).hostname or "").lower()
    if host in REDIRECT_ONLY_HOSTS:
        return ""
    if plan.automatic:
        return _NOT_OURS if hop > 0 else automatic_source_refusal(url, plan.version)
    return release_refusal(url, plan.version)


def download_page(manifest: dict) -> str:
    """The manifest's download page when it is an https page of the
    product's own site or this repository, else the known one. A link the
    banner shows is never anything else (a script address in the manifest
    was put straight into the banner's link)."""
    return safe_link(manifest.get("download_url"), DOWNLOAD_PAGE)


_LINK_HOSTS = ("www.slowbookspro.com", "slowbookspro.com", "dl.slowbookspro.com")
_LINK_GITHUB_PREFIX = "/VonHoltenCodes/SlowBooks-Pro-2026/"


def safe_link(value, fallback: str = "") -> str:
    text = str(value or "").strip()
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return fallback
    if parts.scheme != "https" or parts.username or port not in (None, 443):
        return fallback
    host = (parts.hostname or "").lower()
    if host in _LINK_HOSTS:
        return text
    if host == "github.com" and parts.path.startswith(_LINK_GITHUB_PREFIX):
        return text
    return fallback


# ---------------------------------------------------------------------------
# The manifest
# ---------------------------------------------------------------------------


def _client(timeout: httpx.Timeout | None = None) -> httpx.Client:
    # trust_env=False: no environment variable (a proxy, a certificate file)
    # changes where the update comes from or which certificates are trusted.
    return httpx.Client(
        timeout=timeout or _HTTP_TIMEOUT,
        follow_redirects=False,
        trust_env=False,
        headers={"User-Agent": f"SlowBooksPro/{__version__}"},
    )


def fetch_manifest(timeout: httpx.Timeout | None = None) -> dict:
    """The published manifest, read from MANIFEST_URL and nowhere else.
    ``timeout``: a shorter wait than the usual, for a caller a person is
    waiting on (the launcher at close, #1991)."""
    try:
        with _client(timeout) if timeout is not None else _client() as client:
            with client.stream("GET", MANIFEST_URL) as resp:
                if resp.status_code != 200:
                    raise UpdateRefused(
                        "manifest", "The list of releases could not be read."
                    )
                body = b""
                for chunk in resp.iter_bytes(8192):
                    body += chunk
                    if len(body) > MAX_MANIFEST_BYTES:
                        raise UpdateRefused(
                            "manifest", "The list of releases is too large to read."
                        )
        data = json.loads(body.decode("utf-8"))
    except UpdateRefused:
        raise
    except Exception:
        raise UpdateRefused(
            "manifest", "The list of releases could not be read."
        ) from None
    if not isinstance(data, dict):
        raise UpdateRefused("manifest", "The list of releases could not be read.")
    return data


@dataclass(frozen=True)
class Plan:
    version: str
    url: str
    sha256: str
    plat: str
    # an automatic update (#1991): the release host only, and the
    # installer's own version is the published one exactly
    automatic: bool = False


def plan_from(
    manifest: dict, plat: str, running: str = __version__, *, automatic: bool = False
) -> Plan:
    """What to download, from the manifest, or the reason not to.
    ``automatic``: the plan of an automatic update (#1991), held to
    automatic_source_refusal as well."""
    from app.routes.system import runs_here

    version = str(manifest.get("version", "")).strip()
    if not is_version(version):
        raise UpdateRefused("version", "The published version could not be read.")
    if not newer(version, running):
        raise UpdateRefused(
            "version",
            f"The published version, {version}, is not newer than this one, "
            f"{running}.",
        )
    if not runs_here(manifest):
        raise UpdateRefused(
            "version", f"Version {version} does not run on this version of macOS."
        )
    url = str(manifest.get(f"{plat}_installer_url", "") or "").strip()
    sha = str(manifest.get(f"{plat}_installer_sha256", "") or "").strip().lower()
    if not url or not _SHA256.match(sha):
        raise UpdateRefused(
            "manifest",
            f"Version {version} does not list an installer for this computer.",
        )
    refusal = address_refusal(url, plat) or release_refusal(url, version)
    if not refusal and automatic:
        refusal = automatic_source_refusal(url, version)
    if refusal:
        raise UpdateRefused("address", refusal)
    return Plan(version=version, url=url, sha256=sha, plat=plat, automatic=automatic)


# ---------------------------------------------------------------------------
# The download
# ---------------------------------------------------------------------------


def download(plan: Plan, dest: Path, job: "Job") -> None:
    """Stream the installer to ``dest`` (created new, never overwritten).
    Every hop is checked (hop_refusal) before it is asked for."""
    deadline = time.monotonic() + DOWNLOAD_DEADLINE_SECONDS
    current = plan.url
    try:
        with _client() as client:
            for hop in range(MAX_REDIRECTS + 1):
                refusal = hop_refusal(current, plan, hop)
                if refusal:
                    raise UpdateRefused("address", refusal)
                # identity: the bytes counted and hashed are the file's own
                with client.stream(
                    "GET", current, headers={"Accept-Encoding": "identity"}
                ) as resp:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        location = resp.headers.get("location") or ""
                        current = urljoin(current, location)
                        continue
                    if resp.status_code != 200:
                        raise UpdateRefused(
                            "download",
                            f"The download server answered {resp.status_code}.",
                        )
                    length = resp.headers.get("content-length") or ""
                    total = int(length) if length.isdigit() else 0
                    if total > MAX_INSTALLER_BYTES:
                        raise UpdateRefused(
                            "download",
                            "The installer is larger than an installer can be.",
                        )
                    job.total = total
                    received = 0
                    with open(dest, "xb") as fh:
                        for chunk in resp.iter_bytes(_CHUNK):
                            if job.cancel.is_set():
                                raise Cancelled()
                            if time.monotonic() > deadline:
                                raise UpdateRefused(
                                    "download", "The download took too long."
                                )
                            received += len(chunk)
                            if received > MAX_INSTALLER_BYTES:
                                raise UpdateRefused(
                                    "download",
                                    "The installer is larger than an installer can be.",
                                )
                            fh.write(chunk)
                            job.received = received
                    if total and received != total:
                        raise UpdateRefused("download", "The download was cut short.")
                    return
    except (UpdateRefused, Cancelled):
        raise
    except Exception:
        raise UpdateRefused(
            "download", "The installer could not be downloaded."
        ) from None
    raise UpdateRefused("download", "The download was redirected too many times.")


def sha256_of(path: Path) -> str:
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


# ---------------------------------------------------------------------------
# Verification: Windows
# ---------------------------------------------------------------------------


def _windows_trust_status(path: Path) -> int:
    """WinVerifyTrust's answer for the file's embedded Authenticode
    signature (0 is a valid signature chaining to a trusted root, with
    revocation checked along the chain)."""
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class WINTRUST_FILE_INFO(ctypes.Structure):
        _fields_ = [
            ("cbStruct", wintypes.DWORD),
            ("pcwszFilePath", wintypes.LPCWSTR),
            ("hFile", wintypes.HANDLE),
            ("pgKnownSubject", ctypes.POINTER(GUID)),
        ]

    class WINTRUST_DATA(ctypes.Structure):
        _fields_ = [
            ("cbStruct", wintypes.DWORD),
            ("pPolicyCallbackData", wintypes.LPVOID),
            ("pSIPClientData", wintypes.LPVOID),
            ("dwUIChoice", wintypes.DWORD),
            ("fdwRevocationChecks", wintypes.DWORD),
            ("dwUnionChoice", wintypes.DWORD),
            ("pFile", ctypes.POINTER(WINTRUST_FILE_INFO)),
            ("dwStateAction", wintypes.DWORD),
            ("hWVTStateData", wintypes.HANDLE),
            ("pwszURLReference", wintypes.LPCWSTR),
            ("dwProvFlags", wintypes.DWORD),
            ("dwUIContext", wintypes.DWORD),
            ("pSignatureSettings", wintypes.LPVOID),
        ]

    action = GUID(
        0x00AAC56B,
        0xCD44,
        0x11D0,
        (ctypes.c_ubyte * 8)(0x8C, 0xC2, 0x00, 0xC0, 0x4F, 0xC2, 0x95, 0xEE),
    )  # WINTRUST_ACTION_GENERIC_VERIFY_V2
    file_info = WINTRUST_FILE_INFO(
        ctypes.sizeof(WINTRUST_FILE_INFO), str(path), None, None
    )
    data = WINTRUST_DATA()
    data.cbStruct = ctypes.sizeof(WINTRUST_DATA)
    data.dwUIChoice = 2  # WTD_UI_NONE
    data.fdwRevocationChecks = 1  # WTD_REVOKE_WHOLECHAIN
    data.dwUnionChoice = 1  # WTD_CHOICE_FILE
    data.pFile = ctypes.pointer(file_info)
    data.dwStateAction = 1  # WTD_STATEACTION_VERIFY
    data.dwProvFlags = 0x80  # WTD_REVOCATION_CHECK_CHAIN_EXCLUDE_ROOT
    wintrust = ctypes.WinDLL("wintrust")
    verify = wintrust.WinVerifyTrust
    verify.argtypes = [wintypes.HWND, ctypes.POINTER(GUID), wintypes.LPVOID]
    verify.restype = wintypes.LONG
    status = verify(None, ctypes.byref(action), ctypes.byref(data))
    data.dwStateAction = 2  # WTD_STATEACTION_CLOSE
    verify(None, ctypes.byref(action), ctypes.byref(data))
    return int(status)


def _windows_signer_subject(path: Path) -> str:
    """The subject of the certificate that made the file's (primary)
    embedded signature, as Windows writes a name: "CN=..., O=..., C=US"."""
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.c_void_p)]

    class ALGORITHM(ctypes.Structure):
        _fields_ = [("pszObjId", ctypes.c_char_p), ("Parameters", BLOB)]

    class CERT_INFO(ctypes.Structure):  # the leading fields, up to Subject
        _fields_ = [
            ("dwVersion", wintypes.DWORD),
            ("SerialNumber", BLOB),
            ("SignatureAlgorithm", ALGORITHM),
            ("Issuer", BLOB),
            ("NotBefore", wintypes.FILETIME),
            ("NotAfter", wintypes.FILETIME),
            ("Subject", BLOB),
        ]

    class CERT_CONTEXT(ctypes.Structure):
        _fields_ = [
            ("dwCertEncodingType", wintypes.DWORD),
            ("pbCertEncoded", ctypes.c_void_p),
            ("cbCertEncoded", wintypes.DWORD),
            ("pCertInfo", ctypes.POINTER(CERT_INFO)),
            ("hCertStore", wintypes.HANDLE),
        ]

    crypt32 = ctypes.WinDLL("crypt32")
    query = crypt32.CryptQueryObject
    query.argtypes = [
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.HANDLE),
        ctypes.POINTER(wintypes.HANDLE),
        ctypes.c_void_p,
    ]
    query.restype = wintypes.BOOL
    get_param = crypt32.CryptMsgGetParam
    get_param.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.DWORD),
    ]
    get_param.restype = wintypes.BOOL
    find = crypt32.CertFindCertificateInStore
    find.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    find.restype = ctypes.POINTER(CERT_CONTEXT)
    name_to_str = crypt32.CertNameToStrW
    name_to_str.argtypes = [
        wintypes.DWORD,
        ctypes.POINTER(BLOB),
        wintypes.DWORD,
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    name_to_str.restype = wintypes.DWORD
    crypt32.CertFreeCertificateContext.argtypes = [ctypes.c_void_p]
    crypt32.CertCloseStore.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    crypt32.CryptMsgClose.argtypes = [wintypes.HANDLE]

    encoding = wintypes.DWORD()
    content = wintypes.DWORD()
    fmt = wintypes.DWORD()
    store = wintypes.HANDLE()
    msg = wintypes.HANDLE()
    wide_path = ctypes.create_unicode_buffer(str(path))
    ok = query(
        1,  # CERT_QUERY_OBJECT_FILE
        ctypes.cast(wide_path, ctypes.c_void_p),
        1 << 10,  # CERT_QUERY_CONTENT_FLAG_PKCS7_SIGNED_EMBED
        1 << 1,  # CERT_QUERY_FORMAT_FLAG_BINARY
        0,
        ctypes.byref(encoding),
        ctypes.byref(content),
        ctypes.byref(fmt),
        ctypes.byref(store),
        ctypes.byref(msg),
        None,
    )
    if not ok:
        return ""
    context = None
    try:
        size = wintypes.DWORD(0)
        # CMSG_SIGNER_CERT_INFO_PARAM (7): the first signer's issuer and
        # serial number, which find the signer's certificate in the store
        if not get_param(msg, 7, 0, None, ctypes.byref(size)):
            return ""
        signer = ctypes.create_string_buffer(size.value)
        if not get_param(msg, 7, 0, signer, ctypes.byref(size)):
            return ""
        context = find(
            store,
            0x00010001,  # X509_ASN_ENCODING | PKCS_7_ASN_ENCODING
            0,
            11 << 16,  # CERT_FIND_SUBJECT_CERT
            ctypes.cast(signer, ctypes.c_void_p),
            None,
        )
        if not context:
            return ""
        subject = ctypes.pointer(context.contents.pCertInfo.contents.Subject)
        flags = 3 | 0x02000000  # CERT_X500_NAME_STR | CERT_NAME_STR_REVERSE_FLAG
        length = name_to_str(1, subject, flags, None, 0)
        out = ctypes.create_unicode_buffer(length)
        name_to_str(1, subject, flags, out, length)
        return out.value
    finally:
        if context:
            crypt32.CertFreeCertificateContext(context)
        crypt32.CertCloseStore(store, 0)
        crypt32.CryptMsgClose(msg)


def _windows_product_version(path: Path) -> str:
    """The ProductVersion string in the file's version resource ("" when it
    has none)."""
    import ctypes
    from ctypes import wintypes

    version = ctypes.WinDLL("version")
    version.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p]
    version.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    version.GetFileVersionInfoW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
    ]
    version.GetFileVersionInfoW.restype = wintypes.BOOL
    version.VerQueryValueW.argtypes = [
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.UINT),
    ]
    version.VerQueryValueW.restype = wintypes.BOOL
    size = version.GetFileVersionInfoSizeW(str(path), None)
    if not size:
        return ""
    buf = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(str(path), 0, size, buf):
        return ""
    ptr = ctypes.c_void_p()
    length = wintypes.UINT()
    pairs = []
    if (
        version.VerQueryValueW(
            buf, "\\VarFileInfo\\Translation", ctypes.byref(ptr), ctypes.byref(length)
        )
        and ptr.value
    ):
        words = ctypes.cast(ptr, ctypes.POINTER(wintypes.WORD))
        for i in range(0, length.value // 2, 2):
            pairs.append(f"{words[i]:04x}{words[i + 1]:04x}")
    pairs += ["040904b0", "000004b0"]
    for pair in pairs:
        if (
            version.VerQueryValueW(
                buf,
                f"\\StringFileInfo\\{pair}\\ProductVersion",
                ctypes.byref(ptr),
                ctypes.byref(length),
            )
            and ptr.value
            and length.value
        ):
            return ctypes.wstring_at(ptr.value, length.value).rstrip("\x00").strip()
    return ""


def verify_windows(path: Path, expected_version: str, *, exact: bool = False) -> None:
    status = _windows_trust_status(path)
    if status != 0:
        raise UpdateRefused(
            "signature",
            "Windows did not accept the installer's signature "
            f"(0x{status & 0xFFFFFFFF:08X}).",
        )
    if _windows_signer_subject(path) != WINDOWS_SIGNER_SUBJECT:
        raise UpdateRefused(
            "signer", "The installer is signed, but not by the SlowBooks Pro publisher."
        )
    check_installer_version(
        _windows_product_version(path), expected_version, exact=exact
    )


def check_installer_version(found: str, expected: str, *, exact: bool = False) -> None:
    """The installer's own version is not older than the published one;
    ``exact`` (an automatic update, #1991): it is the published one. A
    release candidate is stamped with the number of the release it is a
    candidate for, so this cannot tell the two apart: the address does
    (release_refusal)."""
    found = (found or "").strip()
    if not is_version(found):
        raise UpdateRefused("version", "The installer's own version could not be read.")
    if exact and _parse(found) != _parse(expected):
        raise UpdateRefused(
            "version",
            f"The installer is version {found}, not the published {expected}.",
        )
    if newer(expected, found):
        raise UpdateRefused(
            "version",
            f"The installer is version {found}, older than the published {expected}.",
        )


# ---------------------------------------------------------------------------
# Verification: macOS
# ---------------------------------------------------------------------------

Runner = Callable[[list[str]], subprocess.CompletedProcess]


def _run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        args, capture_output=True, text=True, timeout=300, check=False
    )


def _team_id(details: str) -> str:
    match = re.search(r"^TeamIdentifier=(.+)$", details or "", re.MULTILINE)
    return match.group(1).strip() if match else ""


def _mac_signed_by_us(target: str, run: Runner, kind: str) -> None:
    """Gatekeeper accepts ``target`` (a notarized Developer ID signature)
    and its signature's Team ID is MACOS_TEAM_ID."""
    strict = run(["/usr/bin/codesign", "--verify", "--strict", target])
    if strict.returncode != 0:
        raise UpdateRefused("signature", f"The {kind}'s signature is not valid.")
    if kind == "disk image":
        assess = ["/usr/sbin/spctl", "--assess", "--type", "open"]
        assess += ["--context", "context:primary-signature", "-v", target]
    else:
        assess = ["/usr/sbin/spctl", "--assess", "--type", "execute", "-v", target]
    gk = run(assess)
    said = (gk.stdout or "") + (gk.stderr or "")
    if gk.returncode != 0 or "source=Notarized Developer ID" not in said:
        raise UpdateRefused(
            "gatekeeper", f"Gatekeeper did not accept the {kind} as notarized."
        )
    details = run(["/usr/bin/codesign", "-dvvv", target])
    text = (details.stdout or "") + (details.stderr or "")
    if details.returncode != 0 or _team_id(text) != MACOS_TEAM_ID:
        raise UpdateRefused(
            "signer", f"The {kind} is signed, but not by the SlowBooks Pro publisher."
        )


def verify_macos(
    path: Path, expected_version: str, run: Runner = _run, *, exact: bool = False
) -> None:
    _mac_signed_by_us(str(path), run, "disk image")
    # The app is dragged out of the image with no quarantine mark (this
    # download set none), so macOS will not assess it at first launch: it is
    # assessed here, and its version read, from a private read-only mount.
    mount = Path(tempfile.mkdtemp(prefix="slowbooks-update-mount-"))
    attached = False
    try:
        attach = run(
            [
                "/usr/bin/hdiutil",
                "attach",
                "-nobrowse",
                "-readonly",
                "-noautoopen",
                "-mountpoint",
                str(mount),
                str(path),
            ]
        )
        if attach.returncode != 0:
            raise UpdateRefused("signature", "The disk image could not be opened.")
        attached = True
        app = mount / MAC_APP_NAME
        _mac_signed_by_us(str(app), run, "app")
        try:
            with open(app / "Contents" / "Info.plist", "rb") as fh:
                found = str(plistlib.load(fh).get("CFBundleShortVersionString", ""))
        except Exception:
            found = ""
        check_installer_version(found, expected_version, exact=exact)
    finally:
        if attached:
            run(["/usr/bin/hdiutil", "detach", str(mount), "-force", "-quiet"])
        shutil.rmtree(mount, ignore_errors=True)


def verify(path: Path, plan: Plan) -> None:
    """Every check for this platform; raises UpdateRefused on the first that
    fails. The checksum first: it is the cheapest and names the file."""
    if not hmac.compare_digest(sha256_of(path), plan.sha256):
        raise UpdateRefused(
            "checksum",
            "The downloaded file's SHA-256 does not match the published one.",
        )
    # an automatic update: the installer's own version is the published one
    strict = {"exact": True} if plan.automatic else {}
    if plan.plat == "windows":
        verify_windows(path, plan.version, **strict)
    elif plan.plat == "macos":
        verify_macos(path, plan.version, **strict)
    else:
        raise UpdateRefused("signature", "This computer cannot check the installer.")


# ---------------------------------------------------------------------------
# Opening the installer
# ---------------------------------------------------------------------------

# Names the app's own environment carries that an installer has no use for.
_PRIVATE_ENV = ("SLOWBOOKS_", "DATABASE_URL", "PAYROLL_", "APP_", "SECRET")


def _installer_env() -> dict:
    import os

    return {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(_PRIVATE_ENV)
        and not any(w in k.upper() for w in ("SECRET", "TOKEN", "PASSWORD", "KEY"))
    }


def launch(path: Path, plat: str) -> None:
    """Open the verified installer. A fixed argument list: the file's own
    path and nothing from the manifest; no shell."""
    try:
        if plat == "windows":
            flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
            try:
                subprocess.Popen(
                    [str(path)],
                    cwd=str(path.parent),
                    env=_installer_env(),
                    close_fds=True,
                    creationflags=flags,
                )
            except OSError as exc:
                if getattr(exc, "winerror", None) != 740:  # elevation required
                    raise
                # An installer that asks for an administrator from the
                # start: the shell opens it (and its UAC prompt), still with
                # no arguments.
                import os

                os.startfile(str(path))  # noqa: S606 - the verified file only
        elif plat == "macos":
            subprocess.Popen(
                ["/usr/bin/open", str(path)],
                env=_installer_env(),
                close_fds=True,
                start_new_session=True,
            )
        else:
            raise OSError("no installer for this computer")
    except Exception:
        raise UpdateRefused("launch", "The installer could not be opened.") from None


def start_installer(path: Path, arguments: tuple[str, ...]) -> subprocess.Popen:
    """Start the verified Windows installer with a fixed list of switches
    (automatic updates, #1991: auto_update_desktop.installer_arguments). No
    shell; the caller waits for it."""
    flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    return subprocess.Popen(
        [str(path), *arguments],
        cwd=str(path.parent),
        env=_installer_env(),
        close_fds=True,
        creationflags=flags,
    )


# ---------------------------------------------------------------------------
# One update at a time
# ---------------------------------------------------------------------------

DONE_STATES = frozenset({"launched", "failed", "cancelled"})


@dataclass
class Job:
    who: str
    from_version: str = __version__
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    state: str = "checking"
    to_version: str = ""
    received: int = 0
    total: int = 0
    check: str = ""
    message: str = ""
    download_url: str = DOWNLOAD_PAGE
    cancel: threading.Event = field(default_factory=threading.Event)

    def public(self) -> dict:
        return {
            "id": self.id,
            "state": self.state,
            "from_version": self.from_version,
            "to_version": self.to_version,
            "received": self.received,
            "total": self.total,
            "check": self.check,
            "message": self.message,
            "download_url": self.download_url,
        }


_lock = threading.Lock()
_current: Job | None = None


def current() -> Job | None:
    return _current


def busy() -> bool:
    job = _current
    return job is not None and job.state not in DONE_STATES


def claim(who: str) -> Job | None:
    """A new job for ``who``, or None while another is under way."""
    global _current
    with _lock:
        if busy():
            return None
        _current = Job(who=who)
        return _current


def _launched_message(plat: str) -> str:
    if plat == "macos":
        return (
            "The installer is open in the Finder. Drag SlowBooks Pro to "
            "Applications and replace the copy there, then quit SlowBooks Pro "
            "and open it again."
        )
    return (
        "The installer is open. Click through it to finish, then open "
        "SlowBooks Pro again."
    )


def run(
    job: Job,
    *,
    plat: str,
    fetch: Callable[[], dict] | None = None,
    fetch_file: Callable[[Plan, Path, Job], None] | None = None,
    check: Callable[[Path, Plan], None] | None = None,
    open_installer: Callable[[Path, str], None] | None = None,
    record: Callable[[Job], None] | None = None,
) -> Job:
    """Do the whole update for ``job``. Every outcome ends in one of
    DONE_STATES, with the folder removed unless the installer was opened.
    The steps default to this module's own (tests pass stand-ins)."""
    fetch = fetch or fetch_manifest
    fetch_file = fetch_file or download
    check = check or verify
    open_installer = open_installer or launch
    folder: Path | None = None
    try:
        manifest = fetch()
        job.download_url = download_page(manifest)
        plan = plan_from(manifest, plat, job.from_version)
        job.to_version = plan.version
        if job.cancel.is_set():
            raise Cancelled()
        folder = Path(tempfile.mkdtemp(prefix="slowbooks-update-"))
        dest = folder / INSTALLER_NAMES[plat]
        job.state = "downloading"
        fetch_file(plan, dest, job)
        if job.cancel.is_set():
            raise Cancelled()
        job.state = "verifying"
        check(dest, plan)
        if job.cancel.is_set():
            raise Cancelled()
        job.state = "launching"
        open_installer(dest, plat)
        folder = None  # the installer is running from it
        job.state = "launched"
        job.message = _launched_message(plat)
    except Cancelled:
        job.state = "cancelled"
        job.message = "The update was cancelled. Nothing was installed."
    except UpdateRefused as refused:
        job.state = "failed"
        job.check = refused.check
        job.message = f"The update was not installed: {refused.sentence}"
    except Exception:
        job.state = "failed"
        job.check = "download"
        job.message = "The update was not installed: something went wrong."
    finally:
        if folder is not None:
            shutil.rmtree(folder, ignore_errors=True)
        if record is not None:
            try:
                record(job)
            except Exception:
                pass  # the outcome stands; the audit log is best-effort here
    return job


def result_words(job: Job) -> str:
    if job.state == "launched":
        return "installer opened"
    if job.state == "cancelled":
        return "cancelled"
    return f"refused: {CHECKS.get(job.check, job.check)}"
