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


def _backfill_cash_basis(db) -> None:
    """#483: a file from before ledger lines carried a basis gets its accrual
    tags and the cash-basis lines of its payments once."""
    from app.services import startup_progress
    from app.services.cash_basis import backfill as cash_basis_backfill

    done = cash_basis_backfill(db, on_progress=startup_progress.report)
    if done["tagged"] or done["payments"] or done["bill_payments"]:
        print(
            "Cash basis: tagged %d accrual line(s), wrote cash lines for "
            "%d payment(s) and %d bill payment(s)"
            % (done["tagged"], done["payments"], done["bill_payments"])
        )
    if done["failed"]:
        # each failure is logged by payment id; it is retried next start
        _server_log.warning(
            "Cash basis: %d payment(s) could not be given cash lines "
            "and were skipped; see the log above for each",
            done["failed"],
        )


def _rewrite_retainage(db) -> None:
    """#778: once per company file, the cash lines of payments on a document
    holding or releasing retainage are rewritten to the 2.31.11 rule; those
    on or before the closing date are kept."""
    from app.services import startup_progress
    from app.services.cash_basis import (
        retainage_pass_sentence as cash_basis_retainage_sentence,
        rewrite_retainage_cash_lines,
    )

    redone = rewrite_retainage_cash_lines(db, on_progress=startup_progress.report)
    if not redone["already_done"] and (
        redone["payments"] or redone["bill_payments"] or redone["kept_closed"]
    ):
        print(cash_basis_retainage_sentence(redone))
    if redone["failed"]:
        _server_log.warning(
            "Cash basis and retainage: the payments on %d document(s) "
            "could not be rewritten and were skipped; see the log above "
            "for each. They are tried again at the next start",
            redone["failed"],
        )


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


# in this order: the balances before anything reads them, the retainage
# rewrite after the lines it rewrites are there
PASSES = (
    ("payment terms list", _seed_payment_terms),
    ("saved sign-in details", _encrypt_plaintext_secrets),
    ("retired settings", _remove_retired_settings),
    ("invoices counted as paid twice", _repair_double_counted),
    ("account balances", _rebuild_balances),
    ("cash-basis lines", _backfill_cash_basis),
    ("cash-basis lines on retainage", _rewrite_retainage),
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
