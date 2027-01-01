# ============================================================================
# Emailed pay stubs (#1950) — email a processed pay run's stubs to the
# employees as locked PDFs, now or on a scheduled day.
# The logic lives in app/services/stub_emails.py; this is the HTTP shell.
#
# An administrator signed in, and nobody else: the role gate in app.main
# already keeps /api/payroll to administrators and refuses every API token
# under /api/payroll/.../stub-emails (an assistant connected to the books is
# a token), and each route says so again, so the rule holds if the gate's
# lists ever change. No answer here holds a password or a Social Security
# digit: an employee's row says which RULE applies, in a word.
# ============================================================================

from datetime import date
from typing import Optional

from fastapi import Depends, HTTPException, Request
from pydantic import Field, StrictBool
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes._roles import reads_mail_server_words, require_admin
from app.routes.payroll._router import router
from app.schemas.common import StrictId, StrictModel
from app.services import stub_emails as svc

TOKEN_REFUSAL = (
    "An API token cannot email pay stubs or schedule them: that is done by an "
    "administrator signed in to SlowBooks Pro."
)


def _administrator(request: Request) -> None:
    """An administrator signed in themselves; never an API token, whatever
    it was granted."""
    if getattr(getattr(request, "state", None), "token_principal", None):
        raise HTTPException(status_code=403, detail=TOKEN_REFUSAL)
    require_admin(request)


def _refused(e: svc.StubEmailRefused) -> HTTPException:
    return HTTPException(status_code=e.status, detail=e.message)


class StubEmailSend(StrictModel):
    # also send to the employees this run's stub already went to
    again: StrictBool = False
    # only these stubs of the run; leave out for every stub
    stub_ids: Optional[list[StrictId]] = Field(default=None, max_length=5000)


class StubEmailSchedule(StrictModel):
    # the day to send; leave out (or null) for the default day: as many
    # days before the pay date as Settings says
    send_on: Optional[date] = None


@router.get("/stub-emails")
def stub_emails_overview(request: Request, db: Session = Depends(get_db)):
    """The pay runs with a scheduled send waiting (or missed), and the runs
    whose last send left someone unsent. Reads only."""
    _administrator(request)
    return svc.overview(db)


@router.post("/stub-emails/run-due")
def stub_emails_run_due(request: Request, db: Session = Depends(get_db)):
    """Send the scheduled pay stub emails whose day has come. Called by an
    administrator's window when it opens; the app also looks on its own
    while it runs. Each schedule runs once however many ask."""
    _administrator(request)
    return svc.run_due(db, date.today())


@router.get("/{run_id}/stub-emails")
def stub_emails_preview(run_id: int, request: Request, db: Session = Depends(get_db)):
    """What Email stubs would do for this pay run and what it has done:
    each employee with the address on their record, which password rule
    applies (`default` or `own`, never a password), whether a send made now
    would write to them and the `reason` when it would not, and how their
    last send went. Also the rules in words, the schedule, and whether pay
    stub emails are paused. Reads only: nothing is sent."""
    _administrator(request)
    try:
        return svc.preview(db, run_id)
    except svc.StubEmailRefused as e:
        raise _refused(e)


@router.post("/{run_id}/stub-emails/send")
def stub_emails_send(
    run_id: int,
    request: Request,
    data: Optional[StubEmailSend] = None,
    db: Session = Depends(get_db),
):
    """Email the run's stubs now, each PDF locked with the employee's
    password. Answers with every employee: sent, failed and why, skipped
    and why, or already sent. Safe to press twice: a stub that has gone is
    not sent again unless `again` is true."""
    _administrator(request)
    data = data or StubEmailSend()
    try:
        return svc.send_run(
            db,
            run_id,
            again=data.again,
            stub_ids=data.stub_ids,
            admin=reads_mail_server_words(request),
        )
    except svc.StubEmailRefused as e:
        raise _refused(e)


@router.put("/{run_id}/stub-emails/schedule")
def stub_emails_schedule(
    run_id: int,
    request: Request,
    data: Optional[StubEmailSchedule] = None,
    db: Session = Depends(get_db),
):
    """Schedule the run's stubs to be emailed on a day: the day before the
    pay date unless Settings or `send_on` says another. Nothing is sent
    now."""
    _administrator(request)
    data = data or StubEmailSchedule()
    try:
        return {"schedule": svc.set_schedule(db, run_id, data.send_on)}
    except svc.StubEmailRefused as e:
        raise _refused(e)


@router.delete("/{run_id}/stub-emails/schedule")
def stub_emails_unschedule(
    run_id: int, request: Request, db: Session = Depends(get_db)
):
    """Take the run's scheduled send away. Nothing is sent."""
    _administrator(request)
    try:
        return {"removed": svc.cancel_schedule(db, run_id), "schedule": None}
    except svc.StubEmailRefused as e:
        raise _refused(e)
