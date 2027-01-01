# ============================================================================
# Emailed pay stubs (#1950) — who a processed pay run's stubs were emailed
# to, and the day a run's stubs are scheduled to go.
#
# One PayStubEmail row per pay stub. A send is claimed before it goes, the
# way a month's statement is (app/models/collections.py): the row is written
# as "sending" under the unique pay_stub_id, so two windows, or a scheduled
# send and Email stubs pressed together, cannot email the same stub twice.
# A failed or skipped row is taken over by the next send; a sent one only
# when the administrator asks for it (Send again).
#
# Neither table holds a password, a Social Security digit or a pay figure:
# `password_rule` is the NAME of the rule that locked the file ("default" or
# "own"), and `error` is a sentence for the screen.
# ============================================================================

from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, String, Text, func

from app.database import Base

# how a stub's row stands
SENDING = "sending"
SENT = "sent"
FAILED = "failed"
SKIPPED = "skipped"

# how a run's schedule stands
SCHEDULED = "scheduled"
DONE = "done"
MISSED = "missed"


class PayStubEmail(Base):
    __tablename__ = "pay_stub_emails"

    id = Column(Integer, primary_key=True, index=True)
    pay_run_id = Column(
        Integer,
        ForeignKey("pay_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    pay_stub_id = Column(
        Integer,
        ForeignKey("pay_stubs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    employee_id = Column(
        Integer, ForeignKey("employees.id"), nullable=False, index=True
    )
    status = Column(String(20), nullable=False)  # sending | sent | failed | skipped
    # the address it went to (or would have); empty when there is none
    recipient = Column(String(254), nullable=False, default="", server_default="")
    # which rule locked the file: default | own (never the password)
    password_rule = Column(String(10), nullable=True)
    trigger = Column(String(20), nullable=False)  # now | again | scheduled
    email_log_id = Column(Integer, ForeignKey("email_log.id"), nullable=True)
    # why it failed or was skipped: a sentence for the screen
    error = Column(Text, nullable=True)
    sent_by = Column(String(100), nullable=True)
    # written when the row is claimed, and again when the send finishes
    sent_at = Column(DateTime(timezone=True), server_default=func.now())


class PayStubEmailSchedule(Base):
    """The day a processed pay run's stubs are to be emailed: one row per
    run. `status` scheduled until the day comes; sending while the send
    runs (claimed in one guarded update, so two processes run it once);
    then done, or missed when SlowBooks Pro was not opened until too long
    after the day (app.services.stub_emails.LATE_DAYS)."""

    __tablename__ = "pay_stub_email_schedules"

    id = Column(Integer, primary_key=True, index=True)
    pay_run_id = Column(
        Integer,
        ForeignKey("pay_runs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    send_on = Column(Date, nullable=False)
    status = Column(String(20), nullable=False, default=SCHEDULED)
    scheduled_by = Column(String(100), nullable=True)
    # what the send did, in a sentence, once it has run
    note = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    # when it was claimed, then when it finished
    ran_at = Column(DateTime(timezone=True), nullable=True)
