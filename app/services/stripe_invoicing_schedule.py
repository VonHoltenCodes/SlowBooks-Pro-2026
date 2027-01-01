"""Ask Stripe every hour about the invoices it sent (#1692).

A desktop install cannot be reached by a webhook, so it asks. Like the
scheduler's run (app/services/scheduler.py), this is for the company the
server was started for, waits until someone has signed in, and is off with
SLOWBOOKS_AUTO_ENTER=0. A company with no invoice at Stripe asks nothing.
"""

import asyncio
import logging
import os

from app.services import quiet_meter, scheduler

logger = logging.getLogger(__name__)

FIRST_DELAY = 120
EVERY = 3600


def run_once() -> None:
    """One round, on a session of its own. Never raises."""
    # looked up at call time, as the scheduler does
    import app.database as database
    from app.models.stripe_invoices import StripeInvoice
    from app.services import stripe_invoicing, stripe_invoicing_sync

    try:
        db = database.SessionLocal()
        try:
            if stripe_invoicing.key_mode(db) is None:
                return
            if db.query(StripeInvoice.id).first() is None:
                return
            signed_in = scheduler._signed_in_as
            if signed_in is None and scheduler.needs_sign_in(db):
                return
            db.info["acting_username"] = signed_in or scheduler.SCHEDULED_RUN
            stripe_invoicing_sync.check_all(db)
        finally:
            db.close()
    except Exception:
        logger.exception("the hourly check of Stripe invoices failed")


async def _keep_checking() -> None:
    await asyncio.sleep(FIRST_DELAY)
    while True:
        # in flight while it runs (#1991): see quiet_meter.working
        with quiet_meter.working():
            await asyncio.to_thread(run_once)
        await asyncio.sleep(EVERY)


def start():
    switch = os.environ.get(scheduler.ENV_SWITCH, "1").strip().lower()
    if switch in ("0", "false", "off", "no"):
        return None
    return asyncio.get_running_loop().create_task(
        _keep_checking(), name="slowbooks-stripe-invoices"
    )
