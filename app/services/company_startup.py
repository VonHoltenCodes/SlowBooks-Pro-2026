"""What is brought up to date in a company's books when they are opened.

Each entry in PASSES is one job, named. Every company a server opens gets the
same list: the one it was started for (app/main.py's lifespan) and, on Server
Edition, each other company the first time it is asked for
(served_companies.open_engine).

Each job runs on its own, in its own session: one that fails is written to
the log under its name and the rest still run. None of them is a reason for
the app not to start. Until 2.34.0 they shared one `except: pass`, so the
first to fail ended all of those after it and said nothing (#1843).

The log line carries the job's name and the kind of error, never the error's
own text: a database error quotes the row it was writing.
"""

import logging
import traceback

logger = logging.getLogger(__name__)
# uvicorn shows this one in the server's own output whatever is configured
_server_log = logging.getLogger("uvicorn.error")


def _seed_payment_terms(db) -> None:
    """A company made through company_service gets its starting payment
    terms there (#664), and one made before 2.31.5 gets them from the
    migration. A database that create_all built on its own (a native
    install started without `alembic upgrade head`) has neither, and every
    form would offer only the terms typed so far. Seeds an empty table only;
    a list in use is never touched."""
    from app.services.payment_terms import ensure_seeded

    ensure_seeded(db)
    db.commit()


def _encrypt_plaintext_secrets(db) -> None:
    """At-rest upgrade: encrypt any legacy plaintext credential rows (SMTP,
    payment, SimpleFIN secrets) on first boot after upgrading."""
    from app.services.settings_service import upgrade_plaintext_secrets

    # Log a constant message only: interpolating anything derived from the
    # secret-touching upgrader trips CodeQL's clear-text-logging taint
    # (alert #38), and the count isn't worth arguing.
    if upgrade_plaintext_secrets(db):
        print("Encrypted legacy plaintext secret settings at rest")


def _remove_retired_settings(db) -> None:
    from app.services.settings_service import remove_retired_settings

    if remove_retired_settings(db):
        print("Removed the settings of a retired integration")


def _bring_to_definition(db) -> None:
    """#1843: what an older version left stored out of step is set to its
    definition, once per set of books; the list is on Books Check."""
    from app.services import startup_progress
    from app.services.realign import bring_to_definition

    startup_progress.report("Checking the stored balances against the payments")
    moved = bring_to_definition(db)
    if moved:
        print(f"Corrected stored figures an older version left on {moved} record(s)")


def _put_back_lowered_counts(db) -> None:
    """2.34.0 lowered the count of an item whose starting quantity, typed
    before 2.27.0, had no stock movement. Books it brought to the definitions
    get those counts back, once (realign.put_back_lowered_counts)."""
    from app.services.realign import put_back_lowered_counts

    back = put_back_lowered_counts(db)
    if back:
        print(f"Put back the count of {back} item(s) the update to 2.34.0 lowered")


def _repair_double_counted(db) -> None:
    """#317: invoices the retired QuickBooks Online import counted as paid
    twice get their paid amount, balance and status back."""
    from app.services.qbo_documents import repair_double_counted_payments

    if repair_double_counted_payments(db):
        print("Repaired invoices the QuickBooks Online import counted as paid twice")


def _rebuild_balances(db) -> None:
    """#490: before 2.29.0 a reclassify moved the line and left the stored
    balance on the old account. The totals are recomputed from the ledger
    once here; books that agree have nothing to do."""
    from app.services import startup_progress
    from app.services.accounting import rebuild_stored_balances

    # #693: the desktop launcher waits while this note changes
    startup_progress.report("Checking account balances against the ledger")
    fixed = rebuild_stored_balances(db)
    if fixed:
        print(f"Recomputed {len(fixed)} stored account balance(s) from the ledger")


def _file_closed_periods(db) -> None:
    """#1843: the payments in a closed period keep the cash-basis lines they
    had. One that has none on file yet (a file from before the cash basis, a
    closing date set by another program) gets them here, once."""
    from app.services.cash_filing import bring_up_to_date

    filed = bring_up_to_date(db)
    if filed:
        print("Cash basis: filed the closed period's lines of %d entries" % filed)


def _count_misplaced_purchase_lines(db) -> None:
    """#821: purchase lines saved on Undeposited Funds or Inventory before
    #785 refused them stay until the bookkeeper moves them; say how many,
    printed so it reaches launcher.log. Nothing when there are none."""
    from app.services.purchase_posting import (
        purchase_lines_on_controls,
        purchase_lines_sentence,
    )

    misplaced = purchase_lines_sentence(purchase_lines_on_controls(db))
    if misplaced:
        print(misplaced)
        logger.info("%s", misplaced)


def _reverse_accruals(db) -> None:
    """#897: an accrued job cost whose Reverses on date has come gets its
    reversing entry, once (the reversal is claimed on the entry, so the next
    start posts nothing); printed for launcher.log."""
    from app.services.accrued_job_costs import reversal_sentence, reverse_due_accruals

    reversed_now = reversal_sentence(reverse_due_accruals(db))
    if reversed_now:
        print(reversed_now)
        logger.info("%s", reversed_now)


REALIGN = "stored figures of an older version"
PUT_BACK = "item counts the update to 2.34.0 lowered"

# in this order: the balances before anything reads them, and first the pass
# that keeps a list of what it changed
PASSES = (
    ("payment terms list", _seed_payment_terms),
    ("saved sign-in details", _encrypt_plaintext_secrets),
    ("retired settings", _remove_retired_settings),
    (REALIGN, _bring_to_definition),
    (PUT_BACK, _put_back_lowered_counts),
    ("invoices counted as paid twice", _repair_double_counted),
    ("account balances", _rebuild_balances),
    ("cash basis of closed periods", _file_closed_periods),
    ("purchase lines on control accounts", _count_misplaced_purchase_lines),
    ("accrued job costs due", _reverse_accruals),
)


def log_failure(name: str, exc: BaseException, company: str = "") -> None:
    """One failed job in the log: its name, the kind of error and where in
    the app it was raised; never the error's text."""
    frames = traceback.extract_tb(exc.__traceback__)
    where = f"{frames[-1].name}, line {frames[-1].lineno}" if frames else "unknown"
    _server_log.error(
        "Start-up job failed and was skipped: %s%s (%s in %s). SlowBooks Pro "
        "started without it and tries it again at the next start.",
        name,
        f" for {company}" if company else "",
        type(exc).__name__,
        where,
    )


def run(new_session, company: str = "") -> list[str]:
    """Run every job on one company's books. `new_session` makes a session
    on them. Returns the names of the jobs that failed; never raises."""
    from app.services import startup_progress

    failed = []
    try:
        for name, job in PASSES:
            try:
                db = new_session()
                try:
                    job(db)
                finally:
                    db.close()  # rolls back whatever a failed job left open
            except Exception as exc:
                failed.append(name)
                log_failure(name, exc, company)
    finally:
        startup_progress.clear()
    return failed
