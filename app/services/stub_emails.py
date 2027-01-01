"""Email a processed pay run's stubs to the employees, each PDF locked with
a password (#1950).

The stub is the one the Stub PDF button makes (paystub_pdf_file), locked
afterward (app.services.pdf_lock, AES-256) with the password of the rule on
the employee's record (app.services.stub_password), and sent through the
company's own outgoing email (send_email: its mail server, or its Google or
Microsoft sign-in; test mode applies as it does to every email). The email
goes to the address on the employee's record and to nobody else: the
always-copy addresses are left off.

What never leaves this module's hands: the password. It is formed, handed
to lock_pdf and dropped. The email's words come from the `pay_stub_email`
template, whose context holds the employee's name, the pay date, the pay
period and the sentence saying how the password is formed, and no amount,
rate, Social Security digit or password, so no edit of the template can
print one. The rows kept (pay_stub_emails), the audit entry and the
emails log say who, when, which rule and whether it went.

Safe to repeat. A send is claimed before it goes: the stub's row is
written as "sending" under a unique index, so a second press, another
window or the scheduled send finds the row and passes the stub over. A
failed or skipped stub is tried again by the next send; a sent one only
with `again` (Send again).

Scheduled sends. A run can be given a day (by default the day before its
pay date; Settings says how many days before). run_due() sends what has
come due: the app calls it a minute after it starts and every fifteen
minutes while it runs (keep_sending, started by the lifespan beside the
other schedules and, like them, for the company the server was started
for, after someone has signed in), and an administrator's window calls it
when it opens (POST /api/payroll/stub-emails/run-due), which covers the
other companies of a Server Edition install. A desktop app that is closed
on the day sends when it is next opened and signed in to, up to LATE_DAYS
after the day; later than that the schedule is marked missed and nothing
is sent until a person presses Send now.

The pause (Settings, Pay Stub Emails) holds both: a scheduled send waits,
and Send now is refused with a sentence, the way a paused monthly
statement run is.
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.email_log import EmailLog
from app.models.email_templates import EmailTemplate
from app.models.payroll import Employee, PayRun, PayRunStatus, PayStub
from app.models.stub_emails import (
    DONE,
    FAILED,
    MISSED,
    SCHEDULED,
    SENDING,
    SENT,
    SKIPPED,
    PayStubEmail,
    PayStubEmailSchedule,
)
from app.services import stub_password
from app.services.email_pause import PAY_STUBS, is_paused
from app.services.settings_service import get_all_settings

logger = logging.getLogger(__name__)

ENTITY_TYPE = "pay_stub"
AUDIT_ACTION = "EMAIL_STUBS"

TEMPLATE_NAME = "pay_stub_email"
TEMPLATE_TYPE = "pay_stub"
# The default words. No amount, rate, Social Security digit or password:
# the context the template is given has none either.
TEMPLATE_SUBJECT = "Your pay stub for {{ pay_date | fdate }}"
TEMPLATE_BODY = """<p>Hello {{ employee_first_name }},</p>
<p>Your pay stub for the pay date {{ pay_date | fdate }} is attached as a PDF. The file is locked with a password.</p>
<p>{{ password_hint }}</p>
<p>If the file will not open, ask the office. Please do not reply with your password or your Social Security number.</p>
<p>{{ company.display_name or company.company_name }}</p>"""

# Settings: how many days before the pay date a scheduled send goes.
DAYS_BEFORE_KEY = "pay_stub_email_days_before"
DAYS_BEFORE_DEFAULT = 1
DAYS_BEFORE_MAX = 14

# A scheduled send still goes this many days after its day (the app was
# closed); later, it is marked missed.
LATE_DAYS = 7
# A claim older than this never finished.
STALE_CLAIM = timedelta(minutes=10)

FIRST_DELAY = 60
EVERY = 15 * 60

NO_EMAIL = "no email address on the employee's record"
PAUSED_MESSAGE = (
    "Pay stub emails are paused, so none were sent. Resume them under "
    "Settings, Payroll and checks, Pay Stub Emails, then try again."
)
PAUSED_DURING = (
    "Pay stub emails were paused during the send, so the rest were not sent."
)
NOT_SET_UP = (
    "Email isn't set up yet, so no pay stubs were sent. Enter your mail "
    "server under Settings, Email, then try again."
)
NOT_PROCESSED = (
    "Only a processed pay run's stubs are emailed. Process the pay run first."
)
TEMPLATE_BROKEN = (
    "The pay stub email template could not be used. Check its variables "
    "under Settings, Email, Email Templates (pay_stub_email)."
)
PREPARE_FAILED = "The pay stub could not be prepared (the server log has the reason)."


class StubEmailRefused(Exception):
    """A send or a schedule that cannot go; ``message`` is for the screen."""

    def __init__(self, message: str, status: int = 400):
        self.message = message
        self.status = status
        super().__init__(message)


# ---- small things -----------------------------------------------------------


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _utc(dt):
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _name(emp) -> str:
    if emp is None:
        return "Employee"
    parts = (emp.first_name, emp.last_name)
    return " ".join(p.strip() for p in parts if p and p.strip()) or "Employee"


def days_before(settings: dict) -> int:
    try:
        n = int(str(settings.get(DAYS_BEFORE_KEY, "")).strip())
    except ValueError:
        return DAYS_BEFORE_DEFAULT
    return n if 0 <= n <= DAYS_BEFORE_MAX else DAYS_BEFORE_DEFAULT


def default_send_on(run: PayRun, settings: dict) -> date:
    return run.pay_date - timedelta(days=days_before(settings))


def _smtp_ready(settings: dict) -> bool:
    return bool((settings.get("smtp_host") or "").strip())


def _get_run(db: Session, run_id: int) -> PayRun:
    run = db.query(PayRun).filter(PayRun.id == run_id).first()
    if run is None:
        raise StubEmailRefused("Pay run not found", 404)
    return run


def _rows(db: Session, run_id: int) -> dict[int, PayStubEmail]:
    rows = db.query(PayStubEmail).filter(PayStubEmail.pay_run_id == run_id).all()
    return {r.pay_stub_id: r for r in rows}


def _release_stale(db: Session, run_id: int) -> None:
    """A 'sending' row older than STALE_CLAIM is a send that never
    finished: marked failed, so the next send tries it again."""
    cutoff = _now() - STALE_CLAIM
    changed = False
    for row in (
        db.query(PayStubEmail)
        .filter(PayStubEmail.pay_run_id == run_id, PayStubEmail.status == SENDING)
        .all()
    ):
        when = _utc(row.sent_at)
        if when is None or when < cutoff:
            row.status = FAILED
            row.error = "The send did not finish."
            changed = True
    if changed:
        db.commit()


# ---- the plan: who would be sent, and who would not -------------------------


def _plan(db: Session, run: PayRun) -> list[dict]:
    """One entry per stub of the run: the employee, the address, the rule
    that applies, and the reason it would be skipped (None when it would
    go). Holds no password."""
    stubs = (
        db.query(PayStub)
        .filter(PayStub.pay_run_id == run.id)
        .order_by(PayStub.id)
        .all()
    )
    ids = {s.employee_id for s in stubs}
    people = {e.id: e for e in db.query(Employee).filter(Employee.id.in_(ids)).all()}
    out = []
    for stub in stubs:
        emp = people.get(stub.employee_id)
        to = ((emp.email if emp else "") or "").strip()
        rule = stub_password.mode_of(emp) if emp else stub_password.DEFAULT
        if emp is None:
            reason = "the employee's record is missing"
        elif not to:
            reason = NO_EMAIL
        else:
            reason = stub_password.why_no_password(emp)
        out.append(
            {"stub": stub, "employee": emp, "to": to, "rule": rule, "reason": reason}
        )
    return out


def _row_view(row: PayStubEmail | None) -> dict:
    if row is None:
        return {"status": None, "sent_at": None, "error": None, "sent_to": None}
    when = _utc(row.sent_at)
    return {
        "status": row.status,
        "sent_at": when.isoformat() if when else None,
        "error": row.error,
        "sent_to": row.recipient or None,
    }


def _schedule_view(sched: PayStubEmailSchedule | None) -> dict | None:
    if sched is None:
        return None
    return {
        "send_on": sched.send_on.isoformat(),
        "status": sched.status,
        "note": sched.note,
        "scheduled_by": sched.scheduled_by,
    }


def rule_words() -> dict:
    """The password rules in words, for Settings and the dialog."""
    return {
        "default": stub_password.RULE_WORDS,
        "default_details": stub_password.RULE_DETAILS,
        "own": stub_password.OWN_WORDS,
        "employee_hint": stub_password.EMPLOYEE_HINT[stub_password.DEFAULT],
    }


def preview(db: Session, run_id: int) -> dict:
    """What Email stubs would do for this run, and what it has done: each
    employee with the address, the rule that applies, whether a send made
    now would write to them and why not, and how their last send went.
    Reads only."""
    run = _get_run(db, run_id)
    settings = get_all_settings(db)
    rows = _rows(db, run.id)
    sched = (
        db.query(PayStubEmailSchedule)
        .filter(PayStubEmailSchedule.pay_run_id == run.id)
        .first()
    )
    items = []
    for p in _plan(db, run):
        row = rows.get(p["stub"].id)
        already = row is not None and row.status == SENT
        items.append(
            {
                "stub_id": p["stub"].id,
                "employee_id": p["stub"].employee_id,
                "employee_name": _name(p["employee"]),
                "to": p["to"] or None,
                "password_rule": p["rule"],
                "will_send": p["reason"] is None and not already,
                "already_sent": already,
                "reason": p["reason"],
                **_row_view(row),
            }
        )
    processed = run.status == PayRunStatus.PROCESSED
    return {
        "pay_run_id": run.id,
        "pay_date": run.pay_date.isoformat(),
        "processed": processed,
        "paused": is_paused(db, PAY_STUBS),
        "email_set_up": _smtp_ready(settings),
        "rules": rule_words(),
        "days_before": days_before(settings),
        "default_send_on": default_send_on(run, settings).isoformat(),
        "schedule": _schedule_view(sched),
        "items": items,
    }


# ---- the email's words ------------------------------------------------------


def template_context(emp, run: PayRun, settings: dict, rule: str) -> dict:
    """Everything the template may say. No amount, rate, digit or password
    is in here, so none can be printed."""
    from app.services.email_service import customer_facing_company

    return {
        "employee_first_name": (emp.first_name or "").strip(),
        "employee_name": _name(emp),
        "pay_date": run.pay_date,
        "period_start": run.period_start,
        "period_end": run.period_end,
        "password_hint": stub_password.EMPLOYEE_HINT[rule],
        "company": customer_facing_company(settings),
    }


def render_email(db: Session, context: dict) -> tuple[str, str]:
    """(subject, html body) from the saved template, or the default words
    when there is none. Raises on a template that cannot be rendered."""
    from app.services.email_service import render_subject, template_env

    tpl = db.query(EmailTemplate).filter(EmailTemplate.name == TEMPLATE_NAME).first()
    subject_text = tpl.subject_template if tpl else TEMPLATE_SUBJECT
    body_text = tpl.body_template if tpl else TEMPLATE_BODY
    env = template_env()
    subject = render_subject(env, subject_text, context)
    body = env.from_string(body_text).render(**context)
    return subject, body


# ---- one stub ---------------------------------------------------------------

# Another window or run holds this stub's send: not sent here, not an error.
TAKEN = object()
# Sent before, and nobody asked for it again.
ALREADY = object()


def _claim(db: Session, run: PayRun, p: dict, trigger: str, again: bool, actor):
    """The stub's row, claimed as 'sending'; TAKEN when another send holds
    it; ALREADY when it was sent and `again` is not asked."""
    stub = p["stub"]
    fields = {
        "status": SENDING,
        "recipient": p["to"],
        "password_rule": p["rule"],
        "trigger": trigger,
        "error": None,
        "sent_by": actor,
        "sent_at": _now(),
    }
    row = PayStubEmail(
        pay_run_id=run.id, pay_stub_id=stub.id, employee_id=stub.employee_id, **fields
    )
    db.add(row)
    try:
        db.commit()
        return row
    except IntegrityError:
        db.rollback()
    existing = (
        db.query(PayStubEmail).filter(PayStubEmail.pay_stub_id == stub.id).first()
    )
    if existing is None:
        return TAKEN
    if existing.status == SENT and not again:
        return ALREADY
    if existing.status == SENDING:
        return TAKEN
    moved = (
        db.query(PayStubEmail)
        .filter(PayStubEmail.id == existing.id, PayStubEmail.status == existing.status)
        .update(
            {getattr(PayStubEmail, k): v for k, v in fields.items()},
            synchronize_session=False,
        )
    )
    db.commit()
    if moved != 1:
        return TAKEN
    db.refresh(existing)
    return existing


def _latest_log_id(db: Session, stub_id: int):
    log = (
        db.query(EmailLog.id)
        .filter(EmailLog.entity_type == ENTITY_TYPE, EmailLog.entity_id == stub_id)
        .order_by(EmailLog.id.desc())
        .first()
    )
    return log[0] if log else None


def _send_one(db, run, p, settings, trigger, again, actor, admin) -> dict:
    """Claim, lock, email and record one stub. The answer is one line of
    the list: status sent, failed, skipped, already_sent or taken, and the
    reason. Commits either way, so a crash later keeps what has gone."""
    from app.routes.payroll.exports import paystub_pdf_file
    from app.services.email_errors import failed_send_line, note_for_last_send
    from app.services.email_service import send_email
    from app.services.pdf_lock import lock_pdf

    stub, emp = p["stub"], p["employee"]
    line = {
        "stub_id": stub.id,
        "employee_id": stub.employee_id,
        "employee_name": _name(emp),
        "to": p["to"] or None,
        "password_rule": p["rule"],
        "status": None,
        "reason": None,
    }
    row = _claim(db, run, p, trigger, again, actor)
    if row is TAKEN:
        return {**line, "status": "taken", "reason": "another send has this stub"}
    if row is ALREADY:
        return {**line, "status": "already_sent"}
    if p["reason"] is not None:
        row.status = SKIPPED
        row.error = p["reason"]
        row.email_log_id = None
        row.sent_at = _now()
        db.commit()
        return {**line, "status": SKIPPED, "reason": p["reason"]}

    ok = ran = False
    error = shown = None
    note = ""
    try:
        subject, body = render_email(
            db, template_context(emp, run, settings, p["rule"])
        )
    except Exception:
        logger.exception("the pay stub email template failed for stub %s", stub.id)
        db.rollback()
        error = shown = TEMPLATE_BROKEN
    else:
        try:
            pdf, file_name = paystub_pdf_file(db, stub)
            # formed here, handed to the lock, and gone: never a variable
            # that is logged, stored or answered
            locked = lock_pdf(pdf, stub_password.password_for(emp))
            ran = True
            ok = send_email(
                db=db,
                to_email=p["to"],
                subject=subject,
                html_body=body,
                attachment_bytes=locked,
                attachment_name=file_name,
                entity_type=ENTITY_TYPE,
                entity_id=stub.id,
                always_copies=False,
            )
            if ok:
                note = note_for_last_send(db, ENTITY_TYPE, stub.id)
            else:
                error = failed_send_line(db, ENTITY_TYPE, stub.id, False, "The email")
                shown = failed_send_line(db, ENTITY_TYPE, stub.id, admin, "The email")
        except stub_password.NoPassword as e:
            # the record changed between the plan and the send
            db.rollback()
            row.status = SKIPPED
            row.error = e.reason
            row.sent_at = _now()
            db.commit()
            return {**line, "status": SKIPPED, "reason": e.reason}
        except Exception:
            # lock_pdf's own error never repeats what it was given, and a
            # traceback holds no values, so this is safe to log whole
            logger.exception(
                "the pay stub email for stub %s could not be prepared", stub.id
            )
            db.rollback()
            error = shown = PREPARE_FAILED
    row.status = SENT if ok else FAILED
    row.email_log_id = _latest_log_id(db, stub.id) if ran else None
    row.error = None if ok else error
    row.sent_at = _now()
    db.commit()
    if ok:
        return {**line, "status": SENT, "reason": note or None}
    return {**line, "status": FAILED, "reason": shown or error}


# ---- a run's send -----------------------------------------------------------


def _summary(results: list[dict]) -> dict:
    def count(status: str) -> int:
        return sum(1 for r in results if r["status"] == status)

    return {
        "sent": count(SENT),
        "failed": count(FAILED),
        "skipped": count(SKIPPED),
        "already_sent": count("already_sent"),
        "taken": count("taken"),
        "held": count("held"),
    }


def _audit(db: Session, run: PayRun, trigger: str, results: list[dict], actor) -> None:
    """The run's send in the audit log: who pressed it (or that it was
    scheduled), and each employee with how it went. Names, statuses and
    reasons only."""
    from app.services.audit import log_event

    log_event(
        db,
        table_name="pay_runs",
        record_id=run.id,
        action=AUDIT_ACTION,
        new_values={
            "trigger": trigger,
            "pay_date": run.pay_date.isoformat(),
            **_summary(results),
            "employees": [
                {
                    "employee_id": r["employee_id"],
                    "employee": r["employee_name"],
                    "status": r["status"],
                    "password_rule": r["password_rule"],
                    "reason": r["reason"],
                }
                for r in results
            ],
        },
        changed_fields=None,
        username=actor,
    )
    db.commit()


def send_run(
    db: Session,
    run_id: int,
    trigger: str = "now",
    again: bool = False,
    stub_ids=None,
    admin: bool = False,
    actor: str | None = None,
) -> dict:
    """Email the run's stubs and report each employee: sent, failed (and
    why), skipped (and why), already sent, or taken by another send.
    `again` also sends to those already sent; `stub_ids` limits the send
    to those stubs. Raises StubEmailRefused for a run that is not
    processed, a pause, or email that is not set up."""
    run = _get_run(db, run_id)
    if run.status != PayRunStatus.PROCESSED:
        raise StubEmailRefused(NOT_PROCESSED, 409)
    if is_paused(db, PAY_STUBS):
        raise StubEmailRefused(PAUSED_MESSAGE)
    settings = get_all_settings(db)
    plan = _plan(db, run)
    if stub_ids is not None:
        wanted = set(stub_ids)
        known = {p["stub"].id for p in plan}
        if not wanted <= known:
            raise StubEmailRefused("A pay stub named is not on this pay run.", 404)
        plan = [p for p in plan if p["stub"].id in wanted]
    if any(p["reason"] is None for p in plan) and not _smtp_ready(settings):
        raise StubEmailRefused(NOT_SET_UP)
    _release_stale(db, run.id)
    actor = actor or db.info.get("acting_username")
    if again:
        trigger = "again" if trigger == "now" else trigger
    results: list[dict] = []
    paused_midway = False
    for p in plan:
        if paused_midway or is_paused(db, PAY_STUBS):
            paused_midway = True
            results.append(
                {
                    "stub_id": p["stub"].id,
                    "employee_id": p["stub"].employee_id,
                    "employee_name": _name(p["employee"]),
                    "to": p["to"] or None,
                    "password_rule": p["rule"],
                    "status": "held",
                    "reason": "pay stub emails were paused",
                }
            )
            continue
        results.append(_send_one(db, run, p, settings, trigger, again, actor, admin))
    _audit(db, run, trigger, results, actor)
    answer = {
        "pay_run_id": run.id,
        "trigger": trigger,
        **_summary(results),
        "results": results,
    }
    if paused_midway:
        answer["stopped"] = PAUSED_DURING
    from app.services.email_errors import with_notes

    return with_notes(answer, [], db)


# ---- scheduling -------------------------------------------------------------


def set_schedule(
    db: Session, run_id: int, send_on: date | None, today: date | None = None
) -> dict:
    """Schedule the run's stubs for `send_on` (None: the default day, so
    many days before the pay date as Settings says). The caller commits
    nothing: this does."""
    run = _get_run(db, run_id)
    if run.status != PayRunStatus.PROCESSED:
        raise StubEmailRefused(NOT_PROCESSED, 409)
    today = today or date.today()
    settings = get_all_settings(db)
    day = send_on or default_send_on(run, settings)
    if day < today:
        raise StubEmailRefused(
            "That day has passed. Pick today or a later day, or use Send now."
        )
    if day > today + timedelta(days=366):
        raise StubEmailRefused("Pick a day within the next year.")
    sched = (
        db.query(PayStubEmailSchedule)
        .filter(PayStubEmailSchedule.pay_run_id == run.id)
        .first()
    )
    if sched is not None and sched.status == SENDING:
        raise StubEmailRefused(
            "This pay run's scheduled send is running now. Try again in a minute.",
            409,
        )
    actor = db.info.get("acting_username")
    if sched is None:
        sched = PayStubEmailSchedule(pay_run_id=run.id)
        db.add(sched)
    sched.send_on = day
    sched.status = SCHEDULED
    sched.scheduled_by = actor
    sched.note = None
    sched.ran_at = None
    try:
        db.commit()
    except IntegrityError:  # another window scheduled it first
        db.rollback()
        raise StubEmailRefused(
            "This pay run was scheduled in another window. Open it again.", 409
        )
    return _schedule_view(sched)


def cancel_schedule(db: Session, run_id: int) -> bool:
    """Take the run's schedule away; False when it had none. A send that
    is running is not stopped."""
    run = _get_run(db, run_id)
    sched = (
        db.query(PayStubEmailSchedule)
        .filter(PayStubEmailSchedule.pay_run_id == run.id)
        .first()
    )
    if sched is None:
        return False
    if sched.status == SENDING:
        raise StubEmailRefused(
            "This pay run's scheduled send is running now. Try again in a minute.",
            409,
        )
    db.delete(sched)
    db.commit()
    return True


def _finish(db: Session, sched_id: int, status: str, note: str) -> None:
    sched = db.get(PayStubEmailSchedule, sched_id)
    if sched is None:
        return
    sched.status = status
    sched.note = note
    sched.ran_at = _now()
    db.commit()


def _sentence(done: dict) -> str:
    parts = [f"{done['sent']} sent"]
    for key, word in (
        ("failed", "failed"),
        ("skipped", "skipped"),
        ("already_sent", "already sent"),
    ):
        if done[key]:
            parts.append(f"{done[key]} {word}")
    return ", ".join(parts) + "."


def run_due(db: Session, today: date | None = None, actor: str | None = None) -> dict:
    """Send every scheduled run whose day has come. Each schedule is
    claimed in one guarded update before anything is sent, so two processes
    (or the app's own task and an administrator's window) run it once.
    Nothing while pay stub emails are paused or email is not set up: the
    schedules wait. Never raises for one run's trouble."""
    today = today or date.today()
    # a claim that never finished goes back to scheduled; the stubs already
    # sent are passed over by their own rows
    cutoff = _now() - STALE_CLAIM
    for stuck in (
        db.query(PayStubEmailSchedule)
        .filter(PayStubEmailSchedule.status == SENDING)
        .all()
    ):
        when = _utc(stuck.ran_at)
        if when is None or when < cutoff:
            stuck.status = SCHEDULED
    db.commit()

    due = (
        db.query(PayStubEmailSchedule)
        .filter(
            PayStubEmailSchedule.status == SCHEDULED,
            PayStubEmailSchedule.send_on <= today,
        )
        .order_by(PayStubEmailSchedule.send_on, PayStubEmailSchedule.id)
        .all()
    )
    if not due:
        return {"ran": False, "reason": "nothing_due", "runs": []}
    if is_paused(db, PAY_STUBS):
        return {"ran": False, "reason": "paused", "runs": []}
    if not _smtp_ready(get_all_settings(db)):
        return {"ran": False, "reason": "no_smtp", "runs": []}
    runs = []
    for sched_id, run_id, send_on in [(s.id, s.pay_run_id, s.send_on) for s in due]:
        moved = (
            db.query(PayStubEmailSchedule)
            .filter(
                PayStubEmailSchedule.id == sched_id,
                PayStubEmailSchedule.status == SCHEDULED,
            )
            .update(
                {
                    PayStubEmailSchedule.status: SENDING,
                    PayStubEmailSchedule.ran_at: _now(),
                },
                synchronize_session=False,
            )
        )
        db.commit()
        if moved != 1:
            continue  # another process has it
        run = db.query(PayRun).filter(PayRun.id == run_id).first()
        if run is None or run.status != PayRunStatus.PROCESSED:
            _finish(
                db,
                sched_id,
                MISSED,
                "The pay run is no longer processed, so its stubs were not sent.",
            )
            continue
        if (today - send_on).days > LATE_DAYS:
            _finish(
                db,
                sched_id,
                MISSED,
                f"SlowBooks Pro was not open within {LATE_DAYS} days of the day "
                "this was scheduled for, so nothing was sent. Use Send now.",
            )
            runs.append({"pay_run_id": run_id, "status": MISSED})
            continue
        try:
            done = send_run(db, run_id, trigger="scheduled", actor=actor)
        except StubEmailRefused as e:
            # paused or unset between the check and the send: it waits
            db.rollback()
            _finish(db, sched_id, SCHEDULED, e.message)
            continue
        except Exception:
            logger.exception(
                "the scheduled pay stub emails for pay run %s failed", run_id
            )
            db.rollback()
            _finish(
                db,
                sched_id,
                DONE,
                "The scheduled send stopped early (the server log has the "
                "reason). Open the pay run and use Send now for the rest.",
            )
            continue
        if done.get("stopped"):
            # paused part-way: the rest go when the pause is lifted
            _finish(db, sched_id, SCHEDULED, done["stopped"])
        else:
            _finish(db, sched_id, DONE, _sentence(done))
        runs.append(
            {
                "pay_run_id": run_id,
                "status": DONE,
                "pay_date": run.pay_date.isoformat(),
                **{k: done[k] for k in ("sent", "failed", "skipped")},
            }
        )
    return {"ran": bool(runs), "reason": None, "runs": runs}


def overview(db: Session) -> dict:
    """For the Payroll page: the runs with a send waiting, and the runs
    whose last send left someone unsent."""
    waiting = (
        db.query(PayStubEmailSchedule)
        .filter(PayStubEmailSchedule.status.in_((SCHEDULED, SENDING, MISSED)))
        .order_by(PayStubEmailSchedule.send_on)
        .all()
    )
    unsent: dict[int, int] = {}
    for run_id, status in db.query(PayStubEmail.pay_run_id, PayStubEmail.status).filter(
        PayStubEmail.status.in_((FAILED, SKIPPED))
    ):
        unsent[run_id] = unsent.get(run_id, 0) + 1
    return {
        "paused": is_paused(db, PAY_STUBS),
        "scheduled": [
            {"pay_run_id": s.pay_run_id, **_schedule_view(s)} for s in waiting
        ],
        "unsent": [{"pay_run_id": k, "count": v} for k, v in sorted(unsent.items())],
    }


# ---- the app's own task -----------------------------------------------------


def run_once(today=date.today) -> dict | None:
    """One look at the schedules for the company this server was started
    for, on a session of its own. Never raises. Nothing until someone has
    signed in to a company that asks for a sign-in, as the other scheduled
    runs wait (app/services/scheduler.py)."""
    # looked up at call time, as the scheduler does
    import app.database as database
    from app.services import scheduler

    try:
        db = database.SessionLocal()
        try:
            signed_in = scheduler._signed_in_as
            if signed_in is None and scheduler.needs_sign_in(db):
                return None
            actor = signed_in or scheduler.SCHEDULED_RUN
            db.info["acting_username"] = actor
            return run_due(db, today(), actor=actor)
        finally:
            db.close()
    except Exception:
        logger.exception("the look at scheduled pay stub emails failed")
        return None


async def _keep_sending() -> None:
    await asyncio.sleep(FIRST_DELAY)
    while True:
        await asyncio.to_thread(run_once)
        await asyncio.sleep(EVERY)


def start():
    """Started by the app's lifespan: the task, or None when
    SLOWBOOKS_AUTO_ENTER=0 (a test run, or a server that wants no
    background work)."""
    from app.services import scheduler

    switch = os.environ.get(scheduler.ENV_SWITCH, "1").strip().lower()
    if switch in ("0", "false", "off", "no"):
        return None
    return asyncio.get_running_loop().create_task(
        _keep_sending(), name="slowbooks-pay-stub-emails"
    )
