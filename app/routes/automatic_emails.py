# ============================================================================
# Automatic Emails (#1680) — each kind of email SlowBooks Pro sends customers
# in a run: whether it is on, its schedule, who gets it, and its pause.
# The logic lives in app/services/automatic_emails.py; this is the HTTP shell.
# ============================================================================

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes._roles import require_admin
from app.schemas.automatic_emails import PauseUpdate, StatementBoxUpdate
from app.services import automatic_emails as svc
from app.services import email_pause

router = APIRouter(prefix="/api/automatic-emails", tags=["automatic-emails"])

Kind = Literal["reminders", "statements", "letters"]


@router.get("")
def list_automatic_emails(db: Session = Depends(get_db)):
    """Each kind of automatic email: its `state` (on, paused or off) and
    `why`, its `schedule` in words, whether SlowBooks Pro starts the run
    `by_itself`, how many customers it applies to and how many of them would
    be written to now, the date it `last_ran` and the date it is `next_due`
    (null when a person starts it). Reads only: nothing is sent."""
    return {"kinds": svc.overview(db)}


@router.put("/{kind}")
def pause_automatic_email(
    kind: Kind, data: PauseUpdate, request: Request, db: Session = Depends(get_db)
):
    """Pause a kind for the whole company, or resume it. No other setting
    and no customer changes, and nothing is sent. An administrator's, as the
    reminder rules and the email settings are."""
    require_admin(request)
    email_pause.set_paused(db, kind, data.paused)
    db.commit()
    return svc.kind_status(db, kind)


@router.get("/{kind}/customers")
def automatic_email_customers(kind: Kind, db: Session = Depends(get_db)):
    """Who gets this kind: each customer with the addresses it goes `to` and
    is copied to (`cc`), whether it `will_send` in a run made now, and the
    `reason` when it would not. For statements every active customer is
    listed, so the ones without a statement can be given one."""
    return {"kind": svc.kind_status(db, kind), "items": svc.customers_of(db, kind)}


@router.post("/statements/customers")
def set_monthly_statements(data: StatementBoxUpdate, db: Session = Depends(get_db)):
    """Tick or clear "Send a monthly statement" on many customers at once: a
    bookkeeper's, as the box on one customer is. Nothing is sent. An id that
    is no customer's changes none of them (404)."""
    changed = svc.set_statement_box(db, data.customer_ids, data.monthly_statement)
    if changed is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    db.commit()
    return {"changed": changed, "monthly_statement": data.monthly_statement}
