# ============================================================================
# System info + update check
#
# /api/system tells the frontend what it's running (version, desktop mode);
# /api/system/update-check compares against the published latest.json on
# dl.slowbookspro.com on desktop installs. There is no setting that turns
# it off: an install that never asks never learns of the next release.
#
# The check is proxied through the backend (not fetched from the browser)
# so the manifest host needs no CORS relationship with the app, and it is
# strictly best-effort: offline, DNS failure, bad JSON — anything at all —
# just means "no update available". Never an error in the user's face.
# ============================================================================

import os
import platform
import sys
import threading
import time

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt
from sqlalchemy.orm import Session

from app import __version__, build_info
from app.database import get_db
from app.services import app_update

router = APIRouter(prefix="/api/system", tags=["system"])

# One address, in app_update, for the check and the in-app update alike; no
# environment variable or setting changes it.
LATEST_URL = app_update.MANIFEST_URL
_CHECK_TTL_SECONDS = 12 * 60 * 60

# Process-lifetime cache: the desktop app runs for a session at a time, so
# one real fetch per half-day is plenty.
_cache: dict = {"at": 0.0, "result": None}

_NO_UPDATE = {"update_available": False}


def _is_desktop() -> bool:
    return os.environ.get("SLOWBOOKS_DESKTOP") == "1"


def _update_check_enabled() -> bool:
    """On for every desktop install, so an install on an old version hears
    about the new one. No setting turns it off."""
    return _is_desktop()


def _is_server_mode() -> bool:
    """True when the launcher is serving beyond loopback (--serve-lan)."""
    return os.environ.get("SLOWBOOKS_SERVER_MODE") == "1"


def _parse(v) -> tuple:
    """'2.1.0' (or 'v2.1.0') → (2, 1, 0) for comparison."""
    out = []
    for chunk in str(v).strip().lstrip("vV").split("."):
        digits = ""
        for ch in chunk:
            if ch.isdigit():
                digits += ch
            else:
                break
        out.append(int(digits) if digits else 0)
    return tuple(out)


def is_newer(remote: str, local: str) -> bool:
    return _parse(remote) > _parse(local)


def _this_macos() -> str:
    """The running macOS version ("15.1"), or "" anywhere else."""
    if sys.platform != "darwin":
        return ""
    return platform.mac_ver()[0] or ""


def runs_here(data: dict) -> bool:
    """Whether the published release can run on this machine. latest.json
    may name the lowest macOS it runs on (`macos_minimum`); a Mac below it
    is not offered an update it could not open. Anywhere else, or with no
    minimum named, every release runs."""
    minimum = str(data.get("macos_minimum", "") or "").strip()
    here = _this_macos()
    if not minimum or not here:
        return True
    return _parse(here) >= _parse(minimum)


@router.get("")
async def system_info():
    # The build identity (#816): About shows <version>+<sha>, the same
    # string the smoke test and Contact support's diagnostics carry.
    sha = build_info.build_sha()
    return {
        "version": __version__,
        "commit": sha,
        "build_version": build_info.version_string(__version__, sha or ""),
        "desktop": _is_desktop(),
        "server_mode": _is_server_mode(),
        "update_check_enabled": _update_check_enabled(),
        # Settings offers "Install updates from inside the app" here only:
        # the installed desktop app on Windows or macOS (#765)
        "in_app_update_offered": _in_app_update_offered(),
    }


def _in_app_update_offered() -> bool:
    return app_update.offered(_is_desktop(), _is_server_mode())


INSTALL_SETTING = "install_updates_in_app"


def _signed_in_admin(request: Request) -> bool:
    """An administrator signed in to SlowBooks Pro: never an API token, the
    AI assistant's included, whatever role it carries."""
    from app.routes._roles import is_admin

    if getattr(getattr(request, "state", None), "token_principal", None):
        return False
    return is_admin(request)


def _setting_on(db: Session) -> bool:
    from app.services.settings_service import get_setting_raw

    return (get_setting_raw(db, INSTALL_SETTING) or "false") == "true"


@router.get("/update-check")
async def update_check(request: Request, db: Session = Depends(get_db)):
    # Only a desktop install asks; the browser-only development server
    # never makes the request, whichever way it is reached.
    if not _update_check_enabled():
        return _NO_UPDATE
    result = dict(await _checked())
    installers = result.pop("installers", ())
    if result.get("update_available"):
        # Update now (#765): the setting is on, this computer's installer is
        # listed, and the one asking is an administrator signed in here.
        result["in_app_update"] = bool(
            _in_app_update_offered()
            and app_update.platform_key() in installers
            and _signed_in_admin(request)
            and _setting_on(db)
        )
    return result


async def _checked() -> dict:
    now = time.monotonic()
    if _cache["result"] is not None and now - _cache["at"] < _CHECK_TTL_SECONDS:
        return _cache["result"]

    result = _NO_UPDATE
    try:
        async with httpx.AsyncClient(timeout=6) as client:
            resp = await client.get(
                LATEST_URL,
                headers={"User-Agent": f"SlowBooksPro/{__version__}"},
            )
            resp.raise_for_status()
            data = resp.json()
        remote = str(data.get("version", "")).strip()
        # The banner puts these links on screen, so only an https page of
        # the product's own site or this repository passes; any other link
        # becomes the known download page (or, for notes, nothing).
        download_url = app_update.download_page(data)
        if (
            app_update.is_version(remote)
            and str(data.get("download_url", "")).strip()
            and is_newer(remote, __version__)
            and runs_here(data)
        ):
            result = {
                "update_available": True,
                "latest_version": remote,
                "download_url": download_url,
                "notes_url": app_update.safe_link(data.get("notes_url")),
                "installers": tuple(
                    plat
                    for plat in app_update.INSTALLER_NAMES
                    if data.get(f"{plat}_installer_url")
                    and data.get(f"{plat}_installer_sha256")
                ),
            }
    except Exception:  # noqa: BLE001 — best-effort by design (see header)
        result = _NO_UPDATE

    _cache["at"] = now
    _cache["result"] = result
    return result


# ---------------------------------------------------------------------------
# Update now (#765): download, verify and open the installer. The route takes
# no address, path or checksum from the browser: it reads the manifest
# itself (app/services/app_update.py).
# ---------------------------------------------------------------------------


def _require_update_allowed(request: Request, db: Session) -> None:
    if not _signed_in_admin(request):
        raise HTTPException(
            status_code=403,
            detail="Only an administrator signed in to SlowBooks Pro can install an update.",
        )
    if not _in_app_update_offered():
        raise HTTPException(
            status_code=403,
            detail="Updates are installed from inside the app only in the "
            "SlowBooks Pro desktop app on Windows and macOS.",
        )
    if not _setting_on(db):
        raise HTTPException(
            status_code=403,
            detail="Installing updates from inside the app is off. An "
            "administrator can turn it on under Settings, Users and security, Updates.",
        )


def _record(job: app_update.Job) -> None:
    """The audit row: who, from which version, to which, and how it ended."""
    from app.database import SessionLocal
    from app.services.audit import log_event

    db = SessionLocal()
    try:
        db.info["acting_username"] = job.who
        log_event(
            db,
            table_name="app_updates",
            record_id=0,
            action="INSTALL",
            new_values={
                "from_version": job.from_version,
                "to_version": job.to_version,
                "result": app_update.result_words(job),
            },
            source="admin",
        )
        db.commit()
    finally:
        db.close()


def _work(job: app_update.Job, plat: str) -> None:
    app_update.run(job, plat=plat, record=_record)


@router.post("/app-update/start")
def start_app_update(request: Request, db: Session = Depends(get_db)):
    _require_update_allowed(request, db)
    who = request.session.get("username") or "operator"
    job = app_update.claim(who)
    if job is None:
        raise HTTPException(status_code=409, detail="An update is already under way.")
    threading.Thread(
        target=_work,
        args=(job, app_update.platform_key()),
        name="slowbooks-app-update",
        daemon=True,
    ).start()
    return job.public()


@router.get("/app-update/status")
def app_update_status(request: Request, db: Session = Depends(get_db)):
    _require_update_allowed(request, db)
    job = app_update.current()
    return job.public() if job is not None else {"state": "idle"}


@router.post("/app-update/cancel")
def cancel_app_update(request: Request, db: Session = Depends(get_db)):
    _require_update_allowed(request, db)
    job = app_update.current()
    if job is not None and job.state not in app_update.DONE_STATES:
        job.cancel.set()
    return job.public() if job is not None else {"state": "idle"}


# ---------------------------------------------------------------------------
# Install updates automatically (#1991): off by default, an administrator's
# choice, kept for the computer (one choice on a server that serves several
# companies). These routes read and change the choice and dismiss the
# notice; nothing here starts an install, and no address, path or checksum
# is taken from the browser. Never an API token, the AI assistant's included.
# ---------------------------------------------------------------------------


@router.get("/activity")
def note_activity():
    """Someone is at the screen. The page asks this, at most every five
    minutes, while there is keyboard or pointer input and it is signed in:
    typing in a form sends nothing else, and a server that updates itself
    overnight waits until nobody has worked for a while (#1991). It reads
    and changes nothing in the books; passing the sign-in check is the
    whole of it. Asked with an API token it answers the same and counts for
    nothing: a program is not someone at the screen."""
    return {"noted": True}


class AutoUpdateChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool
    hour: StrictInt = 2


def _this_install():
    from app.services import auto_update_host

    return auto_update_host.this_install()


def _require_signed_in_admin(request: Request) -> None:
    if not _signed_in_admin(request):
        raise HTTPException(
            status_code=403,
            detail="Only an administrator signed in to SlowBooks Pro can change this.",
        )


@router.get("/auto-update")
def auto_update_choice(request: Request):
    """Whether this install can update itself (and the one sentence that
    says why not), whether an administrator turned that on and for which
    hour, what will happen, and, for an administrator, the notice of the
    last automatic update. For a person signed in, of any role; an API
    token is refused."""
    from app.services import auto_update_admin

    # never an API token, the AI assistant's included: not the read either
    if getattr(getattr(request, "state", None), "token_principal", None):
        raise HTTPException(
            status_code=403,
            detail="An API token cannot read the automatic updates setting.",
        )
    return auto_update_admin.describe(_this_install(), admin=_signed_in_admin(request))


@router.put("/auto-update")
def save_auto_update_choice(data: AutoUpdateChoice, request: Request):
    """An administrator turns automatic updates on or off and, on a Server
    Edition host, picks the hour (0 to 23, the server's own clock). The
    change is written to the Audit Log of every company the server serves."""
    from app.services import auto_update_admin

    _require_signed_in_admin(request)
    win = None
    if sys.platform == "win32":
        from app.services import auto_update_windows as win
    who = request.session.get("username") or "operator"
    try:
        return auto_update_admin.save(
            _this_install(), data.enabled, data.hour, who, win=win
        )
    except auto_update_admin.Refused as exc:
        raise HTTPException(status_code=exc.status, detail=exc.sentence)


@router.post("/auto-update/dismiss")
def dismiss_auto_update_notice(request: Request):
    """The administrator has read the notice: it is not shown again."""
    from app.services import auto_update_admin

    _require_signed_in_admin(request)
    return auto_update_admin.dismiss(_this_install())
