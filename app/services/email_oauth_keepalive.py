"""Weekly background keep-alive for the saved "Sign in with Google or
Microsoft" email sign-in.

Why: a refresh token that goes unused for months expires — Google drops one
after six months idle, Microsoft after 90 days of rolling disuse. A server
that sends no mail for a while would come back to a dead sign-in and an
administrator would have to sign in again. So this task runs once a day and,
for every company already open in this process, refreshes the saved sign-in
when the last refresh is seven days old or more (email_oauth.keepalive_due),
keeping it alive while email goes unsent.

It never opens, unlocks or upgrades a company file that is not already open:
only the companies this process holds engines for are looked at, and each is
skipped unless database.company_engine_is_open says it is open.
"""

import asyncio
import logging
import os
import random
import time

from app.services import email_oauth, quiet_meter

logger = logging.getLogger(__name__)

ENV_SWITCH = "SLOWBOOKS_EMAIL_KEEPALIVE"
CHECK_SECONDS = 24 * 3600
# seconds after start before the first look, so startup is never slowed
FIRST_DELAY = 120


def open_companies() -> list:
    """The companies already open in this process: None (the company the
    server was started for) plus every open company file, sorted."""
    import app.database as database

    with database._company_engines_lock:
        filenames = sorted(database._company_engines.keys())
    return [None] + filenames


def refresh_open_companies(now=time.time) -> int:
    """Refresh the saved sign-in of every open company where it is due;
    return how many were refreshed. Never raises."""
    import app.database as database

    refreshed = 0
    for filename in open_companies():
        if not database.company_engine_is_open(filename):
            continue
        with database.use_company(filename):
            db = database.SessionLocal()
            key = database.served_company() or database.started_company_file() or ""
            try:
                if email_oauth.keep_alive(db, key, None, now):
                    refreshed += 1
            except email_oauth.OAuthError as exc:
                logger.warning(
                    "the weekly email sign-in refresh failed for a company: %s",
                    exc.kind,
                )
            except Exception:
                db.rollback()
                logger.exception("the weekly email sign-in refresh failed")
            finally:
                db.close()
    return refreshed


async def keep_signed_in(
    sleep=asyncio.sleep,
    to_thread=asyncio.to_thread,
    first_delay=FIRST_DELAY,
    check_seconds=CHECK_SECONDS,
    jitter=300,
):
    """Wait, then look once a day forever; a failed look is logged and the
    loop continues. The first wait carries a random jitter of 0..jitter
    seconds so workers started together rarely look at the same moment."""
    await sleep(first_delay + random.uniform(0, jitter))
    while True:
        try:
            # in flight while it runs (#1991): see quiet_meter.working
            with quiet_meter.working():
                await to_thread(refresh_open_companies)
        except Exception:
            logger.exception("the weekly email sign-in refresh failed")
        await sleep(check_seconds)


def start():
    """Start the background task; None when the env switch is off."""
    if os.environ.get(ENV_SWITCH, "1").strip().lower() in ("0", "false", "off", "no"):
        return None
    return asyncio.get_running_loop().create_task(
        keep_signed_in(), name="slowbooks-email-keepalive"
    )


async def stop(task) -> None:
    """Cancel the background task and wait for it to finish."""
    if task is None:
        return
    task.cancel()
    try:
        await task
    except (asyncio.CancelledError, Exception):
        pass
